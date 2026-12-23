"""Additive v15 launcher. Reuse the project's v14 modules and documents."""
from pathlib import Path
import sys
sys.path.insert(1,str(Path(__file__).resolve().parents[1]/'backend'))

if __name__=="__main__":
    try:
        if '--web' in sys.argv:
            import web15
            web15.run()
        elif '--tests' in sys.argv:
            import checks
            checks.run()
        elif '--test-speaker' in sys.argv:
            from audio15 import speaker_test
            speaker_test()
        else:
            import console15
            if '--strict' in sys.argv and '--text' not in sys.argv:
                sys.argv.append('--voice')
            console15.run()
    except (KeyboardInterrupt,EOFError):
        pass
