"""
Jarvis — Voice-Controlled PC Assistant
Entry point: launches the GUI and wires it to the speech + command engines.
"""

import sys
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import os
import socket
import threading

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
os.chdir(PROJECT_ROOT)

from gui.app import JarvisGUI
from engine.speech import listen, speak, speak_async, fast_chime, greet, reset_audio_devices
from engine.commands import process_command
from engine.briefing import deliver_startup_briefing
from engine.wakeword import wake_detector
from engine.study_focus import study_focus_manager

IPC_PORT = 49152


def send_ipc_message(port: int = IPC_PORT, message: str = "WAKEUP", timeout: float = 0.8) -> bool:
    """Send an IPC message to an already running Jarvis instance and verify ACK."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(("127.0.0.1", port))
            s.sendall(f"{message}\n".encode("utf-8"))
            ack = s.recv(64).decode("utf-8", errors="ignore").strip()
            return ack == "ACK"
    except Exception:
        return False


class IPCServer(threading.Thread):
    """Background listener for wake / focus messages from new instances or sleep resume."""

    def __init__(self, port: int, on_message):
        super().__init__(daemon=True)
        self.port = port
        self.on_message = on_message
        self._server_sock = None
        self._running = True

    def run(self):
        try:
            self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._server_sock.bind(("127.0.0.1", self.port))
            self._server_sock.listen(5)
            while self._running:
                try:
                    conn, _ = self._server_sock.accept()
                    with conn:
                        data = conn.recv(1024).decode("utf-8").strip()
                        conn.sendall(b"ACK\n")
                        if data:
                            self.on_message(data)
                except Exception:
                    break
        except Exception as e:
            print(f"[Jarvis-IPC] Server initialization notice: {e}")

    def stop(self):
        self._running = False
        if self._server_sock:
            try:
                self._server_sock.close()
            except Exception:
                pass


class Jarvis:
    """Wires the GUI to the speech ↔ command pipeline."""

    def __init__(self, autostart: bool = False):
        self._running = False
        self.autostart = autostart or ("--autostart" in sys.argv) or (os.getenv("JARVIS_AUTOSTART", "0") == "1")
        self.gui = JarvisGUI(
            on_start_callback=self._start_loop,
            on_stop_callback=self._stop,
        )
        from engine.commands import set_gui
        set_gui(self.gui)

        # Start IPC server so secondary invocations (e.g. from wake-from-sleep) can wake this instance
        self.ipc_server = IPCServer(IPC_PORT, self._handle_ipc_message)
        self.ipc_server.start()

        # Wire Hands-Free Wake Word Detector ('Hey Jarvis')
        wake_detector.on_wake = self._on_wake_word_detected
        self.gui.root.after(800, self._start_wake_detector)
        self.gui.root.after(200, self._warm_subsystems)

        if self.autostart:
            print("[Jarvis] Auto-start mode detected: Activating neural link automatically.")
            self.gui.root.after(1200, self.gui.activate_neural_link)

    def _warm_subsystems(self):
        """Warm local index, local SAPI STT, TTS clip cache, and cloud clients off the UI thread."""
        try:
            from engine.local_router import local_app_index
            from engine.local_stt import local_stt
            from engine.neural_tts import neural_tts
            from engine.brain import clients

            local_app_index.warm_async()
            threading.Thread(target=local_stt.ensure_started, daemon=True, name="Jarvis-STTWarm").start()
            neural_tts.warm_cache()
            clients.warm_async()
        except Exception as e:
            print(f"[Jarvis] Warmup notice: {e}")

    def _start_wake_detector(self):
        try:
            wake_detector.start()
            self.gui.set_status("SYSTEM READY — SAY 'JARVIS' TO ACTIVATE")
        except Exception as e:
            print(f"[Jarvis] Wake word initial start note: {e}")

    def _on_wake_word_detected(self, trailing_command: str = ""):
        print(f"[Jarvis] Wake Word detected! Command: '{trailing_command}'")
        self.gui.root.after(0, lambda: self._handle_wake_word_ui(trailing_command))

    def _handle_wake_word_ui(self, trailing_command: str = ""):
        try:
            from engine.neural_tts import neural_tts
            if neural_tts.is_speaking:
                neural_tts.interrupt()
        except Exception:
            pass
        try:
            self.gui.root.deiconify()
            self.gui.root.lift()
            self.gui.root.attributes("-topmost", True)
            self.gui.root.after(1000, lambda: self.gui.root.attributes("-topmost", False))
            self.gui.root.focus_force()
        except Exception:
            pass

        # Run on-demand wake interaction in background thread
        threading.Thread(target=self._run_wake_interaction, args=(trailing_command,), daemon=True).start()

    def _run_multi_turn_followups(self, keep_going: bool, allow_stop_check: bool = False) -> bool:
        """Keep listening cleanly whenever ActionEngine is waiting for recipient/message/confirmation."""
        from engine.actions import DialogState
        from engine.commands import conversation_manager
        from engine.activity import activity_tracker

        retries = 0
        while conversation_manager.state != DialogState.IDLE and keep_going:
            if allow_stop_check and not self._running:
                break
            activity_tracker.emit("VOICE", f"Listening for follow-up ({conversation_manager.state.value})...", "running")
            fast_chime()
            self.gui.set_status("🎤 Listening for your response …")
            follow_up = listen(timeout=10, phrase_time_limit=25)
            if not follow_up:
                retries += 1
                if retries < 2:
                    speak("I'm listening sir, please go ahead.")
                    continue
                activity_tracker.emit("VOICE", "No follow-up heard; cleared pending prompt.", "info")
                conversation_manager.reset()
                break
            retries = 0
            self.gui.set_command(f'You said: "{follow_up}"')
            keep_going = process_command(follow_up)
        return keep_going

    def _run_wake_interaction(self, trailing_command: str = ""):
        from engine.activity import activity_tracker
        try:
            wake_detector.pause()
            self.gui.set_status("⚡ JARVIS ACTIVE")
            activity_tracker.emit("WAKE", "Wake word triggered", "done")

            cmd = trailing_command.strip() if trailing_command else ""

            if not cmd:
                # Play ~75ms ready chime & start listening immediately (no 1.2s TTS echo wait!)
                fast_chime()
                self.gui.set_status("🎤 Listening … Say your command")
                activity_tracker.emit("VOICE", "Listening to microphone...", "running")
                cmd = listen(timeout=8, phrase_time_limit=25)

            if not cmd:
                activity_tracker.emit("VOICE", "No command detected.", "info")
                self.gui.set_status("SYSTEM READY — SAY 'JARVIS' TO ACTIVATE")
                wake_detector.resume()
                return

            self.gui.set_command(f'You said: "{cmd}"')
            self.gui.set_status("⚙  Processing …")

            try:
                keep_going = process_command(cmd)
            except Exception as e:
                print(f"[Jarvis] Process command error: {e}")
                activity_tracker.step_error("EXEC", str(e))
                try:
                    from engine.self_healing import self_healer
                    fix_res = self_healer.diagnose_and_repair(e, context_prompt=cmd)
                    if fix_res.get("status") == "success":
                        speak(f"Sir, I encountered an internal bug. I have automatically diagnosed and patched the codebase, and recorded the lesson to prevent future occurrences.")
                    else:
                        speak(f"Apologies sir, I encountered an error: {e}")
                except Exception:
                    speak(f"Apologies sir, I encountered an error: {e}")
                keep_going = True

            try:
                keep_going = self._run_multi_turn_followups(keep_going)
            except Exception as exc:
                activity_tracker.step_error("DIALOG", str(exc))

            if not keep_going:
                self._stop()
                return

        except Exception as exc:
            print(f"[Jarvis] Wake interaction error: {exc}")
        finally:
            self.gui.set_status("SYSTEM READY — SAY 'JARVIS' TO ACTIVATE")
            wake_detector.resume()

    def _handle_ipc_message(self, message: str):
        if message == "WAKEUP":
            print("[Jarvis] Received WAKEUP command via IPC.")
            self.gui.root.after(0, self.on_wake_from_sleep)

    def on_wake_from_sleep(self):
        """Called when laptop opens / resumes from sleep and triggers autostart."""
        try:
            reset_audio_devices()
        except Exception:
            pass

        try:
            from engine.neural_tts import neural_tts
            if neural_tts.is_speaking:
                neural_tts.interrupt()
        except Exception:
            pass
        try:
            self.gui.root.deiconify()
            self.gui.root.lift()
            self.gui.root.attributes("-topmost", True)
            self.gui.root.after(1000, lambda: self.gui.root.attributes("-topmost", False))
            self.gui.root.focus_force()
        except Exception:
            pass

        threading.Thread(target=deliver_startup_briefing, daemon=True).start()

    # ── Voice Loop (runs when Activate button clicked manually) ──────────

    def _start_loop(self):
        from engine.activity import activity_tracker
        try:
            wake_detector.pause()
            self._running = True
            self.gui.set_status("Analyzing context & screen …")
            activity_tracker.emit("VOICE", "Neural Link active — preparing startup briefing...", "running")
            try:
                deliver_startup_briefing()
            except Exception as e:
                print(f"[Jarvis] Briefing error: {e}")
                greet()

            # Continuous session loop: stays alive across commands and multi-turn flows
            # until the user clicks Terminate or explicitly says 'goodbye'/'stop listening'.
            idle_timeouts = 0
            while self._running:
                self.gui.set_status("🎤 Listening … Say your command!")
                activity_tracker.emit("VOICE", "Listening for command...", "running")
                fast_chime()
                try:
                    command = listen(timeout=8, phrase_time_limit=25)
                except Exception as e:
                    print(f"[Jarvis] Listen error: {e}")
                    activity_tracker.step_error("VOICE", f"Mic error: {e}")
                    command = None

                if not command:
                    idle_timeouts += 1
                    # Keep listening for a while, or pause cleanly after repeated silence
                    if idle_timeouts >= 3:
                        activity_tracker.emit("VOICE", "No speech detected; returning to wake-word standby.", "info")
                        break
                    continue

                idle_timeouts = 0
                self.gui.set_command(f'You said: "{command}"')
                self.gui.set_status("⚙  Processing …")

                try:
                    keep_going = process_command(command)
                except Exception as e:
                    print(f"[Jarvis] Process command error: {e}")
                    activity_tracker.step_error("EXEC", str(e))
                    speak(f"Apologies sir, I encountered an error: {e}")
                    keep_going = True

                keep_going = self._run_multi_turn_followups(keep_going, allow_stop_check=True)
                if not keep_going:
                    break

        except Exception as e:
            print(f"[Jarvis] Fatal error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self._running = False
            self.gui.mark_stopped()
            self.gui.set_status("SYSTEM READY — SAY 'JARVIS' TO ACTIVATE")
            wake_detector.resume()

    def _stop(self):
        self._running = False
        wake_detector.resume()

    # ── Launch ────────────────────────────────────────────────────────────

    def run(self):
        try:
            self.gui.run()
        finally:
            study_focus_manager.stop_session()
            wake_detector.stop()
            try:
                from engine.local_stt import local_stt
                local_stt.shutdown()
            except Exception:
                pass
            try:
                from engine.neural_tts import neural_tts
                neural_tts.shutdown()
            except Exception:
                pass
            self.ipc_server.stop()


if __name__ == "__main__":
    import traceback
    try:
        # Check if an instance is already running
        if send_ipc_message(IPC_PORT, "WAKEUP"):
            print("[Jarvis] Existing instance detected. Sent WAKEUP command to running instance; exiting duplicate.")
            sys.exit(0)

        print("[Jarvis] Initializing Jarvis...")
        jarvis = Jarvis()
        print("[Jarvis] Starting GUI event loop...")
        jarvis.run()
        print("[Jarvis] GUI closed normally.")
    except BaseException as e:
        if isinstance(e, SystemExit):
            sys.exit(e.code)
        print(f"[Jarvis-Error] {type(e).__name__}: {e}")
        traceback.print_exc()

