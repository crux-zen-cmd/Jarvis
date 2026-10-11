"""
Jarvis — Voice-Controlled PC Assistant
Entry point: launches the GUI and wires it to the speech + command engines.
"""

from gui.app import JarvisGUI
from engine.speech import listen, speak, greet
from engine.commands import process_command


class Jarvis:
    """Wires the GUI to the speech ↔ command pipeline."""

    def __init__(self):
        self._running = False
        self.gui = JarvisGUI(
            on_start_callback=self._start_loop,
            on_stop_callback=self._stop,
        )

    # ── Voice Loop (runs in background thread) ────────────────────────────

    def _start_loop(self):
        self._running = True
        self.gui.set_status("Starting up …")
        greet()
        self.gui.set_status("Listening … Say something!")

        while self._running and self.gui.is_listening:
            self.gui.set_status("🎤  Listening …")
            command = listen()

            if command is None:
                self.gui.set_status("I didn't catch that. Try again …")
                continue

            self.gui.set_command(f'You said: "{command}"')
            self.gui.set_status("⚙  Processing …")

            keep_going = process_command(command)

            if not keep_going:
                self._running = False
                break

            self.gui.set_status("🎤  Listening …")

        self.gui.mark_stopped()

    def _stop(self):
        self._running = False

    # ── Launch ────────────────────────────────────────────────────────────

    def run(self):
        self.gui.run()


if __name__ == "__main__":
    import traceback
    try:
        print("[Jarvis] Initializing Jarvis...")
        jarvis = Jarvis()
        print("[Jarvis] Starting GUI event loop...")
        jarvis.run()
        print("[Jarvis] GUI closed normally.")
    except BaseException as e:
        print(f"[Jarvis-Error] {type(e).__name__}: {e}")
        traceback.print_exc()
