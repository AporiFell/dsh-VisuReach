// Host-only execution policy. No tool accepts a cache, decoder, file lease or plugin path.
import { spawn } from 'node:child_process'
import { createHash, randomUUID } from 'node:crypto'
import { mkdtemp, realpath, rm, stat, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { delimiter, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const SERVICE = fileURLToPath(new URL('./python/shared04/service.py', import.meta.url))
const direct = new Set(['delivery_request','claim_verify','source_resample','evidence_list',
  'evidence_reference','evidence_detail','observation_goal','external_source'])
const integer = { type:'integer' }
const operations = ['R0','R1','R3','R4','E','spatial','amr','dacf','full','gap']
const tools = [
  ['frame_addresses', 'Get exact PTS for source ordinals in requested order. This does not deliver images.',
    {ordinals:{type:'array',items:{...integer,minimum:0},minItems:1,maxItems:96}}, ['ordinals']],
  ['observe', 'Choose an independent measurement over closed integer PTS. dacf, full and gap require the whole source. Only amr accepts an ROI. Outside support remains NOT_COMPUTED. No images or claims.',
    {operation:{type:'string',enum:operations}, lo:integer,hi:integer,
      roi:{type:'array',items:integer,minItems:4,maxItems:4},
      offset:{...integer,minimum:0},limit:{...integer,minimum:1,maximum:64}}, ['operation','lo','hi']],
  ['retrieve','Match PrediLoom capabilities. Advisory only, never video evidence.',{form:{type:'object'}},[]],
  ['locate','Check AKS-L availability or validate a bound half-open request. No ranking without an admitted scorer.',{request:{type:'object'}},[]],
  ['video_close','End this execution task and release its decoder, visual state and private files.',{},[]],
]
const output = {schema:{type:'object',additionalProperties:true},
  render:(_,v)=>[{type:'text',text:JSON.stringify(v)}]}

function check(test, message) {
  if (!test) throw new Error(message)
}

function interpreter(command, config, folder, options) {
  const env = {...process.env, TMPDIR:folder, PYTHONDONTWRITEBYTECODE:'1', PYTHONHASHSEED:'0',
    OPENBLAS_NUM_THREADS:'1', OMP_NUM_THREADS:'1', MKL_NUM_THREADS:'1',
    VISUREACH_NATIVE_FFMPEG:config.ffmpegPath?.includes('/') ? resolve(config.ffmpegPath) : config.ffmpegPath || 'ffmpeg',
    Q5_EW:resolve(options.evidenWeft || process.env.Q5_EW || ''),
    Q5_PL:options.prediLoom ? resolve(options.prediLoom) : ''}
  if (config.ffmpegPath) env.PATH = dirname(resolve(config.ffmpegPath))+delimiter+env.PATH
  const child = spawn(command, ['-P','-B','-X','utf8',SERVICE],
    {env, cwd:folder, detached:true, stdio:['pipe','pipe','pipe']})
  const exit = new Promise(done=>child.once('close',done))
  let active, tail = '', buffer = ''
  child.stderr.setEncoding('utf8')
  child.stderr.on('data', chunk=>{ tail = (tail+chunk).slice(-2400) })
  function stop() {
    if (child.pid && child.exitCode === null && child.signalCode === null) {
      try { process.kill(-child.pid,'SIGKILL') } catch { child.kill('SIGKILL') }
    }
  }
  function fail() {
    stop()
    if (options.diagnostics && tail) process.stderr.write(tail+'\n')
    active?.reject(new Error('Shared execution failed or was cancelled. Check the source, scope and runtime. Reopen to retry.'))
  }
  child.once('error',fail)
  child.stdin.on('error',fail)
  child.once('close',()=>{ if (active) fail() })
  child.stdout.setEncoding('utf8')
  child.stdout.on('data',chunk=>{
    buffer += chunk
    if (!active || buffer.length > 32*1024*1024) return fail()
    if (!buffer.includes('\n')) return
    try {
      const value = JSON.parse(buffer)
      buffer = ''
      active.resolve(value)
    } catch { fail() }
  })
  async function call(message, signal) {
    const line = JSON.stringify(message)+'\n'
    check(!active && Buffer.byteLength(line)<=1048576,'Task busy or request too large')
    check(child.exitCode === null && child.signalCode === null,'Task ended')
    signal?.throwIfAborted()
    const timer = setTimeout(fail, options.timeoutMs ?? 540000)
    signal?.addEventListener('abort',fail,{once:true})
    try {
      return await new Promise((resolve,reject)=>{
        active = {resolve,reject}
        child.stdin.write(line)
      })
    } finally {
      active = undefined
      clearTimeout(timer)
      signal?.removeEventListener('abort',fail)
    }
  }
  return {call, stop, async close() {
    // Process group termination also takes out a decoder blocked on a pipe.
    if (!active && child.exitCode === null && child.signalCode === null) {
      const timer = setTimeout(stop,3000)
      try { await call(['close',{}]) } catch { stop() } finally { clearTimeout(timer) }
    } else stop()
    child.stdin.end()
    await exit
  }}
}

async function identity(path) {
  const s = await stat(path,{bigint:true})
  check(s.isFile(),'Expected a regular video file')
  return [s.dev,s.ino,s.size,s.mtimeNs,s.ctimeNs].join('/')
}

function timelineOf({rows,meta,stream},sha) {
  check(Number.isSafeInteger(stream) && stream >= 0 && stream <= 65535, 'Invalid video stream')
  check(meta.sha256===sha && /^[1-9]\d*\/[1-9]\d*$/.test(meta.time_base) &&
    rows.length && rows.length === meta.source_frame_count, 'Invalid clock binding')
  let last = -1
  for (let index=0; index<rows.length; index++) {
    const [pts,seconds,key,duration] = rows[index]
    if (key===index) last = index
    check(Number.isSafeInteger(pts) && Number.isFinite(seconds) && duration>=0 &&
      Number.isFinite(duration) && key===last && (!index ||
      (rows[index-1].pts<pts && rows[index-1].seconds<seconds)), 'Invalid integer clock')
    rows[index] = {pts,seconds,index,duration}
  }
  return rows
}

export function sharedExecution(ctx, register, config, api) {
  const options = config.sharedExecution
  const profile = options.profile ?? 'B'
  check(['D1','B','F','G'].includes(profile) && process.platform==='linux' &&
    (options.evidenWeft || process.env.Q5_EW) && config.integration !== false &&
    config.claimVerification !== false, 'Shared execution requires Linux, pinned EvidenWeft and evidence tools')
  check(options.timeoutMs === undefined || (Number.isSafeInteger(options.timeoutMs) &&
    options.timeoutMs>0 && options.timeoutMs<=2147483647), 'Invalid timeout')
  const tasks = new Map(), busy = new Set()
  let disposed = false
  const audit = v=>{ if (options.diagnostics) process.stderr.write(JSON.stringify(v)+'\n') }

  async function close(session) {
    const job = tasks.get(session)
    if (!job) return
    tasks.delete(session)
    api.bindings.delete(session)
    try { await job.worker?.close() } finally {
      await rm(job.folder,{recursive:true,force:true})
    }
  }
  ctx.effect(()=>async()=>{
    disposed = true
    await Promise.all([...tasks.keys()].map(close))
  })

  async function checkGrant(job) {
    check(!disposed && await identity(job.path)===job.revision &&
      (!options.authorize || await options.authorize(job.path,job.id)===true),
      'Source withdrawn or changed. Reopen the authorized video.')
  }

  async function open(path, exec) {
    const session = exec.agent.session
    await close(session)
    const source = await realpath(resolve(path))
    const revision = await identity(source)
    const job = {id:randomUUID(), path:source, revision, folder:await mkdtemp(join(tmpdir(),'visureach-'))}
    tasks.set(session,job)
    await checkGrant(job)
    const sha = await api.hash(source)
    check(sha!==api.excluded,'This withdrawn source is unavailable.')
    job.worker = interpreter(api.python,config,job.folder,options)
    const result = await job.worker.call({path:source,sha,id:job.id,profile},exec.signal)
    const timeline = timelineOf(result,sha)
    const {meta} = result
    const manifest = {video_path:source,video_sha256:sha,probe:{width:meta.width,height:meta.height},
      time_base:meta.time_base,start:meta.start,end:meta.end,duration_seconds:meta.end-meta.start,
      source_frame_count:timeline.length,pool:[],clock_only:true,catalog_path:join(job.folder,'catalog.json')}
    const binding = {stream:result.stream,manifest,timeline,ledger:api.ledger(job.id),catalog:{frames:[]},
      catalogByFrame:new Map(),goal:null,taskId:null,executionId:job.id}
    await checkGrant(job)
    await api.assertSource(binding)
    await binding.ledger.append({event:'video_open',at:new Date().toISOString(),path:source,
      video_sha256:sha,reused_index:false,execution:job.id,stream:result.stream,profile:result.profile,clock:result.clock})
    binding.seekOriginals = async (ids, target, signal) => {
      // Tiny forward reads cost less than starting a speculative decoder.
      if (result.profile === 'D1' || ids.at(-1) < 300) return false
      try {
        await checkGrant(job)
        const request = {ids, target, clock:result.clock, keys:result.keys, stream:binding.stream,
          pts:ids.map(i => timeline[i].pts)}
        const {accepted, event} = await job.worker.call(['native', request], signal)
        await checkGrant(job)
        signal?.throwIfAborted()
        audit({stage:'native',events:[event]})
        return accepted === true
      } catch (error) {
        // An expired grant, worker death or cancellation is not a seek miss.
        await close(session)
        throw error
      }
    }
    job.binding = binding
    api.bindings.set(session,binding)
    audit({stage:'open',events:result.events,clock:result.clock,keys:result.keys})
    return {video_sha256:sha,stream:result.stream,width:meta.width,height:meta.height,time_base:meta.time_base,
      source_frames:timeline.length,first:timeline[0].pts,last:timeline.at(-1).pts,
      duration_seconds:manifest.duration_seconds,clock:result.clock,requested:profile,profile:result.profile,
      reused_index:false,catalogue:'NOT_COMPUTED',evidence:'NOT_OBSERVED',checkpoint:'PARTIAL'}
  }

  async function promote(job,signal) {
    const b = job.binding
    const clock = JSON.stringify({source:b.manifest.video_sha256,stream:b.stream,base:b.manifest.time_base,
      rows:b.timeline.map(r=>[r.pts,r.seconds,r.duration])})
    const file = join(job.folder,'clock.json')
    await writeFile(file,clock,{flag:'wx',mode:0o600})
    const clockPin = createHash('sha256').update(clock).digest('hex')
    const {manifest,catalog,wave,reused} = await api.index({...config,cacheDir:job.folder},
      job.path,signal,{file,clockPin})
    check(!reused && manifest.video_sha256===b.manifest.video_sha256 &&
      manifest.time_base===b.manifest.time_base && manifest.source_frame_count===b.timeline.length &&
      manifest.pool.every(r=>b.timeline[r.source_frame]?.pts===r.pts), 'Catalogue clock changed')
    Object.assign(b,{manifest,catalog,wave,catalogByFrame:api.catalogIndex(catalog)})
  }

  async function execute(tool,args,exec) {
    const session = exec.agent?.session
    check(session && !disposed && !busy.has(session),'Shared task unavailable or busy')
    busy.add(session)
    let fatal = true
    try {
      exec.signal?.throwIfAborted()
      if (tool.name==='video_close') { await close(session); return {closed:true} }
      if (tool.name==='video_open') return await open(args.path,exec)
      let job = tasks.get(session)
      check(job?.binding,'Open a video first')
      await checkGrant(job)
      if (tool.name==='observation_goal' && job.binding.taskId && args.goal?.trim()) {
        // A new purpose starts a fresh execution, even on the same source.
        await open(job.path,exec)
        job = tasks.get(session)
      }
      const b = job.binding
      let result
      if (tool.name==='frame_addresses') {
        const ids = args.ordinals
        check(Array.isArray(ids) && ids.length && ids.length<=96 && ids.every(i=>
          Number.isSafeInteger(i) && i>=0 && i<b.timeline.length),'Invalid ordinal')
        result = {time_base:b.manifest.time_base,stream:b.stream,pts:ids.map(i=>b.timeline[i].pts),
          evidence:'NOT_OBSERVED'}
      } else if (['observe','retrieve','locate'].includes(tool.name)) {
        const {value,events,counters} = await job.worker.call([tool.name,args],exec.signal)
        audit({stage:tool.name,events,counters})
        result = value
      } else {
        if (b.manifest.clock_only && !direct.has(tool.name)) await promote(job,exec.signal)
        // Ordinary tool validation (including a missing goal) can be retried.
        fatal = false
        result = await tool.execute(args,exec)
        fatal = true
      }
      await checkGrant(job)
      exec.signal?.throwIfAborted()
      return result
    } catch (error) {
      if (fatal || exec.signal?.aborted) await close(session)
      throw error
    } finally { busy.delete(session) }
  }

  function wrap(tool) {
    if (tool.name==='video_open') {
      tool = {...tool,output,description:'Open a fresh local video task and bind its exact source clock. Catalogue tools build the normal catalogue on first use. Set observation_goal before requesting images.'}
    }
    return register({...tool,execute:(args,exec)=>execute(tool,args??{},exec)})
  }
  for (const [name,description,properties,required] of tools)
    wrap({name,description,parameters:{type:'object',properties,required,additionalProperties:false},output})
  return wrap
}
