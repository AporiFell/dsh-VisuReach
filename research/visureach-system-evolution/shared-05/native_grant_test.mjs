// Exercise the host grant both before and after the private seek RPC.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdtemp, readdir, rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const path = process.env.SHARED_PLUGIN
  ? pathToFileURL(resolve(process.env.SHARED_PLUGIN,'index.js'))
  : new URL('../../../video_observer_offline060/index.js',import.meta.url)
const {apply} = await import(path)
const folder = await mkdtemp(join(tmpdir(),'grant-test-'))
const video = join(folder,'moving.mp4')
const prior = process.env.TMPDIR
const entries = new Map(), effects = []
const exec = {agent:{id:'test',session:{},options:{provider:'local',model:'image'}}}
const call = (name,args={}) => entries.get(name).execute(args,exec)
let reads = 0, denyAt = Infinity, saved = 0
try {
  process.env.TMPDIR = folder
  execFileSync('ffmpeg',['-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=24:d=16',
    '-c:v','libx264','-g','16',video])
  const ctx = {
    tools:{register:t=>entries.set(t.name,t)},effect:f=>effects.push(f()),
    get(name) {
      if (name==='llm') return {resolveModelInfo:()=>({inputModalities:['image']})}
      if (name==='attachments') return {saveImage(){saved++; throw Error('unexpected image')}}
    },
  }
  apply(ctx,{guide:false,cacheDir:join(folder,'cache'),pythonPath:process.env.SHARED_PYTHON,
    sharedExecution:{profile:'B',authorize:file=>file===video && ++reads!==denyAt}})
  for (const offset of [2,3]) {
    await call('video_open',{path:video})
    await call('observation_goal',{goal:'Inspect one exact frame at the end.'})
    const {pts} = await call('frame_addresses',{ordinals:[350]})
    // delivery entry, before worker, after worker. Revoke access for one check only.
    denyAt = reads+offset
    await assert.rejects(call('delivery_request',{pts,reason:'Inspect a late native frame.'}),/withdrawn/)
    assert.equal(saved,0)
    assert.ok(!(await readdir(folder)).some(name=>name.startsWith('visureach-')))
    await assert.rejects(call('frame_addresses',{ordinals:[350]}),/Open a video/)
  }
  console.log('PASS grant withdrawal before and after native seek, no attachment, no retained task')
} finally {
  for (const dispose of effects) await dispose?.()
  if (prior) process.env.TMPDIR = prior
  else delete process.env.TMPDIR
  await rm(folder,{recursive:true,force:true})
}
