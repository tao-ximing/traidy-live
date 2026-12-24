"""The only terminal the test VS Code has: Enter runs the tests of this folder, nothing else can be started from it."""
import subprocess,sys
while True:
    try: input("Press Enter to run the tests > ")
    except EOFError: break
    subprocess.run([sys.executable,"-m","unittest","-v"],timeout=30)
