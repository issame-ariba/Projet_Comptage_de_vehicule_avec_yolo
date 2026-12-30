"""Balayage brut sans prédiction : scan.npy (T x W x 3) + crops zoomés.
usage: scan.py VIDEO LINE_Y OUTDIR  -> scan.npy
       scan.py crop OUTDIR X0 X1 F0 F1 OUT.png [scale]"""
import cv2,sys,numpy as np,os
if sys.argv[1]=='crop':
    out=sys.argv[2]; x0,x1,f0,f1=map(int,sys.argv[3:7]); sc=float(sys.argv[8]) if len(sys.argv)>8 else 2; fy=float(sys.argv[9]) if len(sys.argv)>9 else sc
    s=np.load(os.path.join(out,'scan.npy'))[f0:f1,x0:x1]
    img=cv2.resize(s,None,fx=sc,fy=fy,interpolation=cv2.INTER_NEAREST)
    pad=60; canvas=np.full((img.shape[0]+30,img.shape[1]+pad,3),30,np.uint8); canvas[30:,pad:]=img
    for f in range(f0-f0%10,f1,10):
        if f<f0: continue
        y=30+int((f-f0)*fy); col=(90,90,90) if f%50 else (0,200,255)
        cv2.line(canvas,(pad,y),(canvas.shape[1],y),col,1)
        if f%50==0: cv2.putText(canvas,str(f),(2,y+5),0,0.45,(0,200,255),1)
    for x in range(x0-x0%50,x1,50):
        if x<x0: continue
        X=pad+int((x-x0)*sc); cv2.line(canvas,(X,30),(X,canvas.shape[0]),(0,200,255),1); cv2.putText(canvas,str(x),(X+2,20),0,0.45,(0,200,255),1)
    cv2.imwrite(sys.argv[7],canvas); sys.exit()
cap=cv2.VideoCapture(sys.argv[1]); ly=int(sys.argv[2]); rows=[]
while True:
    ok,f=cap.read()
    if not ok: break
    rows.append(f[ly])
os.makedirs(sys.argv[3],exist_ok=True); np.save(os.path.join(sys.argv[3],'scan.npy'),np.array(rows)); print(len(rows),rows[0].shape)

