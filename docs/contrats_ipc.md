# Contrats des interfaces et files IPC

Reference interne pour garder les memes formats de donnees entre nos 5 fichiers.

## 1. Parametres par defaut
- Resolution : `640 x 480` (tableau NumPy `(480, 640, 3)` en `uint8` RGB)
- Cadence camera : `1.0` seconde
- Timeout HTTP : `2.0` secondes
- Seuil pixel : `25` sur `255`
- Seuil de surface : `2.0 %` (reglable de `1.0 %` a `20.0 %`)
- Cooldown alertes : `60.0` secondes
- Rafraichissement GUI : `50` ms (`root.after(50, ...)`)
- Attente max arret calcul : `3.0` secondes avant `terminate()`

## 2. Files et signaux IPC
- `image_queue` (`multiprocessing.Queue(maxsize=5)`) :
  - `CameraClient` met `(timestamp, frame)` dedans.
  - Si la file est pleine, on retire le plus vieux message avec `get_nowait()` avant de mettre le nouveau (`drop-oldest`).
- `result_queue` (`multiprocessing.Queue()`) :
  - `ImageProcessor` met `(timestamp, frame, diff_percent, is_intrusion)` dedans.
  - Seul `MainOrchestrator` lit cette file pour ne pas perdre de messages entre modules.
- `stop_event` (`multiprocessing.Event()`) :
  - Mis a `True` par `MainOrchestrator` quand on arrete la surveillance ou qu'on ferme la fenetre.
- `shared_threshold` (`multiprocessing.Value('d', 2.0)`) :
  - Partage le seuil du curseur GUI avec le processus `ImageProcessor`.
- `status_queue` (`queue.Queue()`) :
  - File simple dans le processus principal pour envoyer les messages `(niveau, source, texte)` vers le journal GUI.

## 3. Classes et methodes principales
- `camera_client.py` -> `CameraClient` : `fetch_frame()`, `start_capture(stop_event, pause_event)`, `start_thread(...)`, `update_config(...)`
- `image_processor.py` -> `ImageProcessor` : `compute_diff(frame, area_threshold)`, `reset()`, plus `run_worker(...)`
- `alert_manager.py` -> `AlertManager` : `process_result(ts, diff, is_intrusion)`, `send_sms(msg)`, `send_email(sujet, msg)`, `send_test_alert()`, `configure_from_dict(cfg)`
- `gui_tkinter.py` -> `GUI_Tkinter` : `update_display(frame, diff, is_intrusion)`, `append_log(niveau, source, msg)`, `set_connection_state(connectee, detail)`, `get_config()`
- `main.py` -> `MainOrchestrator` : `start()`, `pause()`, `stop()`, `shutdown()`, `on_threshold_change(val)`, `on_apply_config(cfg)`, `_poll_events()`, `run()`
