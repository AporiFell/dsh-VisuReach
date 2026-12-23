import os
import subprocess
import sys
import unittest

from benchmark.resources import descendants, memory, tree_cpu


class ResourceTree(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'linux', 'Linux procfs required')
    def test_cpu_includes_unreaped_worker(self):
        code = ('import sys, time\n'
                'while time.process_time() < 0.15: pass\n'
                'print("ready", flush=True); sys.stdin.readline()')
        with subprocess.Popen([sys.executable, '-c', code], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as child:
            try:
                self.assertEqual(child.stdout.readline(), 'ready\n')
                tree = tree_cpu(list(descendants(os.getpid())))
                self.assertGreater(tree - tree_cpu([os.getpid()]), .10)
            finally:
                child.stdin.close()

    @unittest.skipUnless(sys.platform == 'linux', 'Linux procfs required')
    def test_child_memory_is_included(self):
        before = memory(os.getpid())
        code = 'import sys; data = bytearray(32 * 1024**2); print("ready", flush=True); sys.stdin.readline()'
        with subprocess.Popen([sys.executable, '-c', code], start_new_session=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
            try:
                self.assertEqual(child.stdout.readline(), 'ready\n')
                self.assertIn(child.pid, set(descendants(os.getpid())))
                during = memory(os.getpid())
                for a, b in zip(before, during):
                    self.assertGreater(b - a, 28)
            finally:
                child.stdin.close()
