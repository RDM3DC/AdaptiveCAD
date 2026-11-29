"""Launch an experimental character editor: python -m adaptivecad.organic_editor_ui."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from adaptivecad.organic_character import CharacterRecipe
from adaptivecad.organic_editor import (
    JOINTS,
    SURFACES,
    Editor,
    EditorState,
    decode_state,
    encode_state,
    export_character,
    preview,
)
from adaptivecad.organic_equipment import GROUPS, EquipmentRecipe
from adaptivecad.organic_face import FaceParameters


class CharacterWindow:
    def __init__(self,root):
        self.root=root
        root.title("AdaptiveCAD | Organic character editor")
        root.geometry("1160x820")
        self.editor=Editor()
        self.pending=None
        self.photo=None
        self.loading=True
        self.variables={}
        self.angles={}
        self.status=tk.StringVar(value="Ready")
        self.head_only=tk.BooleanVar(value=False)
        self.lod=tk.StringVar(value="far")
        self.surface=tk.StringVar(value="camouflage")
        self.seed=tk.StringVar(value="42")
        panel=ttk.Frame(root,padding=10)
        panel.pack(side="left",fill="y")
        view=ttk.Frame(root,padding=10)
        view.pack(side="right",fill="both",expand=True)
        ttk.Label(panel,text="CHARACTER AUTHORING").pack(anchor="w")
        tabs=ttk.Notebook(panel)
        tabs.pack(fill="both",expand=True)
        shape,face,pose,material,gear=[ttk.Frame(tabs,padding=8) for _ in range(5)]
        for name,page in (("Body",shape),("Face",face),("Pose",pose),("Material",material),("Gear",gear)):
            tabs.add(page,text=name)
        self.slider(shape,"height","Height (m)",1.2,2.3,1.78)
        self.slider(shape,"build","Body build",.75,1.35,1.)
        for name in FaceParameters.__dataclass_fields__:
            self.slider(face,name,name.title(),-1,1,0.)
        for joint in JOINTS:
            self.slider(pose,joint,joint.replace("_"," ").title(),-120,120,0.,self.angles)
        ttk.Label(material,text="Surface preset").pack(anchor="w")
        box=ttk.Combobox(material,textvariable=self.surface,values=SURFACES,state="readonly")
        box.pack(fill="x")
        box.bind("<<ComboboxSelected>>",self.schedule)
        ttk.Label(material,text="Material seed").pack(anchor="w")
        ttk.Entry(material,textvariable=self.seed).pack(fill="x")
        self.seed.trace_add("write",self.schedule)
        self.slider(material,"wear","Wear",0,1,.25)
        self.gear_enabled=tk.BooleanVar(value=False)
        ttk.Checkbutton(gear,text="Enable equipment",variable=self.gear_enabled,
                        command=self.schedule).pack(anchor="w")
        self.gear_switches={}
        self.gear_offsets={}
        for group in GROUPS:
            var=tk.BooleanVar(value=True)
            self.gear_switches[group]=var
            ttk.Checkbutton(gear,text=group.title(),variable=var,
                            command=self.schedule).pack(anchor="w")
        self.pouches=tk.StringVar(value="3")
        ttk.Label(gear,text="Front pouches").pack(anchor="w")
        count=ttk.Combobox(gear,textvariable=self.pouches,values=("0","1","2","3","4"),state="readonly")
        count.pack(fill="x")
        count.bind("<<ComboboxSelected>>",self.schedule)
        sockets=ttk.Notebook(gear)
        sockets.pack(fill="x",pady=6)
        for group in GROUPS:
            page=ttk.Frame(sockets,padding=4)
            sockets.add(page,text=group.title())
            self.gear_offsets[group]={}
            for axis in ("x","y","z"):
                self.slider(page,axis,axis.upper()+" offset (m)",-.08,.08,0.,self.gear_offsets[group])
        ttk.Label(panel,text="Geometry detail").pack(anchor="w")
        box=ttk.Combobox(panel,textvariable=self.lod,values=("far","mid","near"),state="readonly")
        box.pack(fill="x")
        box.bind("<<ComboboxSelected>>",self.schedule)
        ttk.Button(panel,text="Load recipe",command=self.load).pack(fill="x",pady=2)
        ttk.Button(panel,text="Save recipe",command=self.save).pack(fill="x",pady=2)
        ttk.Button(panel,text="Export posed OBJ",command=self.export).pack(fill="x",pady=2)
        ttk.Button(panel,text="Reset",command=lambda:self.apply(EditorState())).pack(fill="x",pady=2)
        self.picture=ttk.Label(view,anchor="center")
        self.picture.pack(fill="both",expand=True)
        camera=ttk.Frame(view)
        camera.pack(fill="x")
        self.slider(camera,"yaw","Orbit",-180,180,0.)
        self.slider(camera,"pitch","Elevation",-45,45,0.)
        ttk.Checkbutton(camera,text="Head close-up",variable=self.head_only,
                        command=self.schedule).pack(anchor="w")
        ttk.Label(view,textvariable=self.status,wraplength=680).pack(fill="x")
        self.loading=False
        self.schedule()

    def slider(self,parent,key,label,lo,hi,value,store=None):
        store=self.variables if store is None else store
        row=ttk.Frame(parent)
        row.pack(fill="x",pady=2)
        ttk.Label(row,text=label).pack(side="left")
        var=tk.DoubleVar(value=value)
        store[key]=var
        readout=tk.StringVar(value=f"{value:.2f}")
        ttk.Label(row,textvariable=readout,width=8).pack(side="right")
        def changed(*_):
            readout.set(f"{var.get():.2f}")
            self.schedule()
        var.trace_add("write",changed)
        ttk.Scale(parent,from_=lo,to=hi,variable=var,length=230).pack(fill="x")

    def state(self):
        values={k:v.get() for k,v in self.variables.items()}
        face=FaceParameters(**{k:values[k] for k in FaceParameters.__dataclass_fields__})
        equipment=None
        if self.gear_enabled.get():
            settings={k:v.get() for k,v in self.gear_switches.items()}
            settings.update({k+"_offset":tuple(v[a].get() for a in ("x","y","z"))
                             for k,v in self.gear_offsets.items()})
            equipment=EquipmentRecipe(**settings,pouch_count=int(self.pouches.get()))
        return EditorState(CharacterRecipe(values["height"],values["build"],face,int(self.seed.get())),
                           self.lod.get(),self.surface.get(),values["wear"],
                           {k:v.get() for k,v in self.angles.items() if v.get()!=0},equipment)

    def schedule(self,*_):
        if self.loading:
            return
        if self.pending is not None:
            self.root.after_cancel(self.pending)
        self.pending=self.root.after(150,self.refresh)

    def refresh(self):
        self.pending=None
        try:
            state=self.state()
            c,points,maps=self.editor.evaluate(state)
            image=preview(c,points,maps,yaw=self.variables["yaw"].get(),
                          pitch=self.variables["pitch"].get(),size=(600,540),
                          head_only=self.head_only.get())
            self.photo=ImageTk.PhotoImage(image)
            self.picture.configure(image=self.photo)
            triangles=sum(len(p.mesh.faces) for p in c.parts.values())
            self.status.set(f"{state.lod.upper()} | {triangles:,} triangles | "
                            "CPU shaded preview • experimental geometry")
        except (ValueError,tk.TclError) as exc:
            self.status.set(str(exc))

    def apply(self,state):
        self.loading=True
        try:
            self.variables["height"].set(state.recipe.height)
            self.variables["build"].set(state.recipe.build)
            for k in FaceParameters.__dataclass_fields__:
                self.variables[k].set(getattr(state.recipe.face,k))
            self.variables["wear"].set(state.wear)
            self.seed.set(str(state.recipe.seed))
            self.lod.set(state.lod)
            self.surface.set(state.surface)
            for k,v in self.angles.items():
                v.set(state.angles.get(k,0))
            self.gear_enabled.set(state.equipment is not None)
            gear=state.equipment or EquipmentRecipe()
            self.pouches.set(str(gear.pouch_count))
            for k,v in self.gear_switches.items():
                v.set(getattr(gear,k))
                for axis,value in zip(("x","y","z"),getattr(gear,k+"_offset")):
                    self.gear_offsets[k][axis].set(value)
        finally:
            self.loading=False
        self.schedule()

    def load(self):
        filename=filedialog.askopenfilename(filetypes=[("JSON recipe","*.json")])
        if filename:
            try:
                with open(filename,encoding="utf-8") as f:
                    self.apply(decode_state(f.read(16385)))
            except (OSError,ValueError) as exc:
                messagebox.showerror("Recipe error",str(exc))

    def save(self):
        filename=filedialog.asksaveasfilename(defaultextension=".json",
                                            filetypes=[("JSON recipe","*.json")])
        if filename:
            try:
                data=encode_state(self.state())
                with open(filename,"w",encoding="utf-8") as f:
                    f.write(data)
            except (OSError,ValueError) as exc:
                messagebox.showerror("Recipe error",str(exc))

    def export(self):
        from pathlib import Path
        parent=filedialog.askdirectory(title="Select parent directory for a new character-export folder")
        if parent:
            try:
                dest=Path(parent)/"character-export"
                export_character(dest,self.state(),self.editor)
                messagebox.showinfo("Export complete",str(dest))
            except (OSError,ValueError) as exc:
                messagebox.showerror("Export error",str(exc))


def main():
    root=tk.Tk()
    CharacterWindow(root)
    root.mainloop()


if __name__=="__main__":
    main()
