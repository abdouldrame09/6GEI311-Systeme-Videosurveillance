# Interface graphique Tkinter (ecran de configuration et ecran de surveillance)


class GUI_Tkinter:
    def __init__(self, root, initial_config=None, orchestrator=None):
        self.root = root
        self.config_data = dict(initial_config or {})
        self.orchestrator = orchestrator

        self.root.title("Videosurveillance - 6GEI311")
        self.canvas_video = None
        self.status_indicator = None
        self.diff_gauge = None

    def update_display(self, frame, diff_percent, is_intrusion):
        # reste a afficher l'image, la jauge et le voyant vert/rouge
        pass

    def append_log(self, level, source, message):
        # reste a ajouter une ligne horodatee dans le journal
        pass

    def set_connection_state(self, connected, detail=""):
        # reste a mettre a jour l'etat de connexion camera
        pass

    def get_config(self):
        return dict(self.config_data)
