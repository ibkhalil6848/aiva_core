import tkinter as tk
from PIL import Image, ImageTk
class AivaImageViewer:
    def __init__(self, root):

        self.win = tk.Toplevel(root)
        self.win.title("AIVA Image Viewer")
        self.win.geometry("1200x900")
        self.win.withdraw()

        # Output area
    def open_image(self, image_path:str):
        self.image = Image.open(image_path)
        self.photo = ImageTk.PhotoImage(self.image)

        label = tk.Label(self.win, image=self.photo, width=1200, height=900)
        label.pack()
        self.win.deiconify()
    
    def close(self):
        self.win.withdraw()
        

    

