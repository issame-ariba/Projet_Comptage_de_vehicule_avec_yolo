"""montage.py VIDEO LINE_Y OUT.png X0 Y0 X1 Y1 COLS f1 f2 ...  (aucune prédiction)"""
import cv2,sys,numpy as np
v,ly,out=sys.argv[1],int(sys.argv[2]),sys.argv[3]; x0,y0,x1,y1,cols=map(int,sys.argv[4:9]); fr=[int(a) for a in sys.argv[9:]]
cap=cv2.VideoCapture(v); fps=cap.get(cv2.CAP_PROP_FPS) or 30
seq=v.endswith('.webm'); tiles=[]; cache={}
if seq:
    i=0
    while True:
        ok,img=cap.read()
        if not ok or i>max(fr): break
        if i in fr: cache[i]=img
        i+=1
for f in fr:
    if seq: img=cache[f].copy()
    else:
        cap.set(cv2.CAP_PROP_POS_FRAMES,f); ok,img=cap.read()
    cv2.line(img,(0,ly),(img.shape[1],ly),(255,0,255),1)
    t=img[y0:y1,x0:x1].copy(); s=480/t.shape[1]; t=cv2.resize(t,None,fx=s,fy=s)
    cv2.putText(t,f'{f} ({f/fps:.2f}s)',(5,22),0,0.65,(0,255,255),2); tiles.append(t)
while len(tiles)%cols: tiles.append(np.zeros_like(tiles[0]))
cv2.imwrite(out,np.vstack([np.hstack(tiles[i:i+cols]) for i in range(0,len(tiles),cols)]))
