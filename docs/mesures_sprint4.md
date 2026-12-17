# Mesures de performance et qualite - Sprint 4

Environnement de test : Windows 11, Python 3.14.2, GPU integre Intel Iris Xe (CUDA non disponible).
Images testees : paires JPEG 640x480 (`tests/fixtures/01_reference_calme.jpg` et `03_intrusion_detectee.jpg`).

## Temps de traitement par image (100 iterations apres echauffement JIT)

| Methode | Temps moyen par image | Observation |
| :--- | :--- | :--- |
| NumPy pur | 8.06 ms | Calcul matriciel standard |
| Numba CPU (`@njit(parallel=True)`) | 0.22 ms | Gain d'environ 36x par rapport a NumPy pur |
| Numba GPU CUDA (`@cuda.jit`) | A mesurer au labo UQAC | Repli automatique sur CPU sur ce PC (`cuda.is_available() == False`) |
| Pipeline IPC (`spawn` + queues) | 3.47 ms | Aller-retour complet `image_queue` -> `run_worker` -> `result_queue` |

## Verification qualite et tests

- Suite complete `pytest -v` : 27 tests passes en moins de 10 s (8.56 s a 9.05 s).
- Zero `import cv2` dans l'ensemble des fichiers `.py`.
- Zero cle API, jeton ou mot de passe dans les fichiers suivis par Git (variables chargees via `.env`).
