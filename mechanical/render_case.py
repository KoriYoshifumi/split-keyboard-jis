"""ケースの図を描く: make_case.py left <中間フォルダ> と right を実行した後に render_case.py <中間フォルダ> case"""
import pickle,vtk,numpy as np,sys
from vtk.util.numpy_support import numpy_to_vtk,numpy_to_vtkIdTypeArray
S=sys.argv[1];O=sys.argv[2]
D={s:pickle.load(open(f"{S}/{s}.pkl","rb")) for s in("left","right")}
COL=dict(plate=(.35,.38,.42),cover=(.22,.24,.27),bottom=(.22,.24,.27),pcb=(.1,.45,.25),caps=(.93,.92,.88),sw=(.95,.85,.35),mcu=(.15,.3,.7),tent10=(.85,.45,.25),bolt=(.8,.8,.85))
def actor(m,c,T=None,cut=None):
    v=np.array(m[0],float);f=np.array(m[1],np.int64)
    p=vtk.vtkPoints();p.SetData(numpy_to_vtk(v,deep=1));ca=vtk.vtkCellArray()
    ca.SetCells(len(f),numpy_to_vtkIdTypeArray(np.hstack([np.full((len(f),1),3),f]).ravel().astype(np.int64),deep=1))
    pd=vtk.vtkPolyData();pd.SetPoints(p);pd.SetPolys(ca)
    cl=vtk.vtkCleanPolyData();cl.SetInputData(pd);cl.SetAbsoluteTolerance(1e-4);cl.ToleranceIsAbsoluteOn();last=cl
    acts=[]
    if cut is not None:
        pl=vtk.vtkPlane();pl.SetOrigin(*cut[0]);pl.SetNormal(*cut[1]);pc=vtk.vtkPlaneCollection();pc.AddItem(pl)
        k=vtk.vtkClipClosedSurface();k.SetInputConnection(cl.GetOutputPort());k.SetClippingPlanes(pc);k.SetGenerateFaces(1);last=k
    n=vtk.vtkPolyDataNormals();n.SetInputConnection(last.GetOutputPort());n.SplittingOn();n.SetFeatureAngle(25)
    mp=vtk.vtkPolyDataMapper();mp.SetInputConnection(n.GetOutputPort());mp.ScalarVisibilityOff()
    a=vtk.vtkActor();a.SetMapper(mp);a.GetProperty().SetColor(*c);a.GetProperty().SetAmbient(.25);a.GetProperty().SetDiffuse(.8)
    if T: a.SetUserTransform(T)
    return a
def shot(fn,acts,pos,foc,par,size=(1600,950),up=(0,0,1)):
    r=vtk.vtkRenderer();r.SetBackground(1,1,1);[r.AddActor(a) for a in acts]
    w=vtk.vtkRenderWindow();w.SetOffScreenRendering(1);w.SetMultiSamples(8);w.SetSize(*size);w.AddRenderer(r)
    l=vtk.vtkLightKit();l.AddLightsToRenderer(r)
    c=r.GetActiveCamera();c.SetPosition(*pos);c.SetFocalPoint(*foc);c.SetViewUp(*up);c.ParallelProjectionOn();c.SetParallelScale(par);r.ResetCameraClippingRange();w.Render()
    g=vtk.vtkWindowToImageFilter();g.SetInput(w);g.ReadFrontBufferOff();x=vtk.vtkPNGWriter();x.SetFileName(fn);x.SetInputConnection(g.GetOutputPort());x.Write()
def tr(dx,dy,dz,rot=None):
    t=vtk.vtkTransform();t.PostMultiply()
    if rot:
        (p,q,s)=rot;t.Translate(*[-a for a in p]);t.RotateWXYZ(s,q[0]-p[0],q[1]-p[1],q[2]-p[2]);t.Translate(*p)
    t.Translate(dx,dy,dz);return t
def scene(keys,tent):
    A=[]
    for s,dx in(("left",0),("right",175)):
        for k in keys:
            if k=="tent10": A.append(actor(D[s][k],COL[k],tr(dx,0,0)))
            else: A.append(actor(D[s][k],COL[k],tr(dx,0,0,D[s]["tentrot"] if tent else None)))
    return A
K=["plate","cover","bottom","pcb","caps","mcu"]
shot(f"{O}/assembled.png",scene(K+["sw"],False),(170,-420,330),(168,-40,0),115)
shot(f"{O}/tented.png",scene(K+["sw","tent10"],True),(168,-600,170),(168,-40,12),115,(1600,700))
E=[]
for k,dz in(("bottom",0),("pcb",35),("mcu",35),("plate",65),("cover",75),("sw",90),("caps",120)): E.append(actor(D["left"][k],COL[k],tr(0,0,dz)))
shot(f"{O}/exploded_left.png",E,(320,-420,300),(66,-38,55),115,(1200,1200))
# ネジ中心を通る断面 (左 H8 x=114.3)
C=[actor(D["left"][k],COL[k],None,((114.3,0,0),(-1,0,0))) for k in("bottom","pcb","plate","cover","bolt","caps","mcu")]
shot(f"{O}/section.png",C,(400,-60,0),(114.3,-62,4),17,(1600,700))
shot(f"{S}/bottom_in.png",[actor(D["right"]["bottom"],(.6,.62,.66))],(80,-250,350),(80,-38,0),85)
shot(f"{S}/under.png",[actor(D["left"]["bottom"],(.6,.62,.66)),actor(D["left"]["plate"],COL["plate"],tr(150,0,0))],(140,-250,-350),(140,-38,0),85)
