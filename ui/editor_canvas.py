"""Editor canvas selection and corner transform gestures in document coordinates."""
import math
from PyQt5.QtCore import Qt, pyqtSignal, QPointF, QRectF
from PyQt5.QtGui import QColor, QPen, QBrush, QPainterPath, QPolygonF, QPixmap, QPainter, QImage, QTransform
from PyQt5.QtWidgets import QGraphicsItem
from ui.studio_canvas import StudioCanvas


class EditorCanvas(StudioCanvas):
    layerPicked = pyqtSignal(object)
    cornerResized = pyqtSignal(int, object)
    areaSelected = pyqtSignal(object)
    colorPicked = pyqtSignal(object)
    maskPainted = pyqtSignal(object)
    maskPreview = pyqtSignal(object)
    maskSizeStep = pyqtSignal(int)
    moveDragged = pyqtSignal(object)  # [dx, dy] normalized while dragging; None when the drag ends or is cancelled
    nudged = pyqtSignal(float, float)
    layerClicked = pyqtSignal(object)  # a click without dragging: select only this layer  # arrow-key move in document pixels

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True);self.brush_cursor=None;self.brush_position=None
        self.document_layers=[]; self.document_size=(1,1)
        self.handles=[]; self.outline_points=None; self.resize_corner=None
        self.drag_items=[]; self.drag_offset=(0.,0.)

    def outline(self, points):
        for handle in self.handles:self.scene().removeItem(handle)
        self.handles=[];self.outline_points=points
        visible_points=points if self.tool in ('move','transform') else None
        super().outline(visible_points)
        if visible_points:
            w,h=self.image_size
            for x,y in points:
                handle=self.scene().addRect(QRectF(-3,-3,6,6),QPen(QColor('#d4d4df')),QBrush(QColor('#34343b')))
                handle.setFlag(QGraphicsItem.ItemIgnoresTransformations);handle.setPos(x*w,y*h);handle.setZValue(102)
                self.handles.append(handle)

    def set_frame(self, frame):
        self.clear_drag_layers()
        super().set_frame(frame)
        self.draw_area()

    def set_pixels(self, pixels):
        self.clear_drag_layers()
        super().set_pixels(pixels)

    def set_drag_layers(self, background, sprite):
        """Show the document split into a still background and the moving layers, so a drag only moves a picture."""
        self.clear_drag_layers()
        w=self.image_size[0]
        for z,pixels in ((50,background),(51,sprite)):
            ph,pw,channels=pixels.shape
            image=QImage(pixels.data,pw,ph,pixels.strides[0],QImage.Format_RGBA8888 if channels==4 else QImage.Format_RGB888).copy()
            item=self.scene().addPixmap(QPixmap.fromImage(image));item.setTransformationMode(Qt.SmoothTransformation)
            self.drag_scale=w/pw;item.setTransform(QTransform.fromScale(self.drag_scale,self.drag_scale));item.setZValue(z);self.drag_items.append(item)
        self.image_item.setVisible(False)
        if self.resize_corner is not None and getattr(self,'drag_target',None):self.reshape_outline(self.drag_target)
        else:self.shift_outline(*self.drag_offset)

    def clear_drag_layers(self):
        for item in self.drag_items:self.scene().removeItem(item)
        self.drag_items=[];self.image_item.setVisible(True)

    def set_area(self, points=None, inverted=False):
        self.area_points=points; self.area_inverted=inverted; self.draw_area()

    def draw_area(self):
        for item in getattr(self,'area_items',[]): self.scene().removeItem(item)
        self.area_items=[]
        points=getattr(self,'area_points',None)
        if not points:return
        w,h=self.image_size
        path=QPainterPath()
        for ring in points.get('rings',[]) if isinstance(points,dict) else [points]:
            path.addPolygon(QPolygonF([QPointF(x*w,y*h) for x,y in ring]));path.closeSubpath()
        if getattr(self,'area_inverted',False):path.addRect(0,0,w,h)
        for color,style in [('#111111',Qt.SolidLine),('#ffffff',Qt.DashLine)]:
            pen=QPen(QColor(color),1,style);pen.setCosmetic(True)
            item=self.scene().addPath(path,pen);item.setZValue(110);self.area_items.append(item)

    def cancel_gesture(self):
        self.maskPreview.emit(None)
        self.hide_brush_cursor()
        if getattr(self,'move_start',None) is not None:self.move_start=None;self.shift_outline(0,0);self.clear_drag_layers();self.moveDragged.emit(None)
        if self.resize_corner is not None and self.outline_points:self.clear_drag_layers();self.reshape_outline(self.outline_points);self.moveDragged.emit(None)
        self.edit_points=[];self.resize_corner=None;self.points=[]
        if self.overlay is not None:self.scene().removeItem(self.overlay);self.overlay=None
        self.unsetCursor()

    def shift_outline(self,dx,dy):
        """Slide the selection outline and handles with the pointer; the real move is committed on release."""
        w,h=self.image_size;self.drag_offset=(dx,dy)
        if self.selection:self.selection.setPos(dx*w,dy*h)
        if len(self.drag_items)==2:self.drag_items[1].setPos(dx*w,dy*h)
        if getattr(self,'extra_outline',None) is not None:self.extra_outline.setPos(dx*w,dy*h)
        for handle,(x,y) in zip(self.handles,self.outline_points or []):handle.setPos((x+dx)*w,(y+dy)*h)

    def drag_active(self):
        return getattr(self,'move_start',None) is not None or self.resize_corner is not None

    def corner_target(self,pos):
        """Outline after dragging the grabbed corner to pos, mirroring how the window applies the resize."""
        w,h=self.image_size;pts=[(x*w,y*h) for x,y in self.outline_points];i=self.resize_corner
        q=self.mapToScene(pos);qx,qy=q.x(),q.y()
        if getattr(self,'projective_handles',False):
            pts[i]=(qx,qy)
        else:
            ax,ay=pts[(i+2)%4];e1=(pts[(i+1)%4][0]-ax,pts[(i+1)%4][1]-ay);e3=(pts[(i+3)%4][0]-ax,pts[(i+3)%4][1]-ay)
            tx,ty=qx-ax,qy-ay
            if getattr(self,'uniform_resize',False):  # several layers scale together, keeping proportions
                dx,dy=e1[0]+e3[0],e1[1]+e3[1];s1=s3=max(.01,(tx*dx+ty*dy)/max(dx*dx+dy*dy,1e-8))
            else:
                det=e1[0]*e3[1]-e1[1]*e3[0]
                if abs(det)<1e-9:return None
                s1=max(1e-3,(tx*e3[1]-ty*e3[0])/det);s3=max(1e-3,(e1[0]*ty-e1[1]*tx)/det)
            b1=(ax+s1*e1[0],ay+s1*e1[1]);b3=(ax+s3*e3[0],ay+s3*e3[1])
            pts[(i+1)%4]=b1;pts[(i+3)%4]=b3;pts[i]=(b1[0]+s3*e3[0],b1[1]+s3*e3[1])
        return [(x/w,y/h) for x,y in pts]

    def reshape_outline(self,points):
        """Stretch the grabbed layers' picture and outline to the dragged corners without re-rendering."""
        w,h=self.image_size;self.drag_target=points
        old=QPolygonF([QPointF(x*w,y*h) for x,y in self.outline_points]);new=QPolygonF([QPointF(x*w,y*h) for x,y in points])
        if self.selection:self.selection.setPolygon(new)
        for handle,(x,y) in zip(self.handles,points):handle.setPos(x*w,y*h)
        transform=QTransform()
        if QTransform.quadToQuad(old,new,transform) and getattr(self,'extra_outline',None) is not None:self.extra_outline.setTransform(transform)
        if len(self.drag_items)==2:
            if QTransform.quadToQuad(old,new,transform):
                k=self.drag_scale;self.drag_items[1].setTransform(QTransform.fromScale(k,k)*transform)

    def move_offset(self,pos,modifiers):
        x,y=self.raw_normalized(pos);dx,dy=x-self.move_start[0],y-self.move_start[1]
        if modifiers&Qt.ShiftModifier:  # Shift keeps the move on one axis
            if abs(dx*self.image_size[0])>=abs(dy*self.image_size[1]):dy=0.
            else:dx=0.
        return [dx,dy]

    def keyPressEvent(self,event):
        if event.key()==Qt.Key_Escape:
            self.cancel_gesture();event.accept();return
        arrows={Qt.Key_Left:(-1,0),Qt.Key_Right:(1,0),Qt.Key_Up:(0,-1),Qt.Key_Down:(0,1)}
        if self.tool=='move' and event.key() in arrows:
            step=10. if event.modifiers()&Qt.ShiftModifier else 1.
            self.nudged.emit(arrows[event.key()][0]*step,arrows[event.key()][1]*step);event.accept();return
        if self.tool=='mask_brush' and event.key() in (Qt.Key_BracketLeft,Qt.Key_BracketRight):
            self.maskSizeStep.emit(-5 if event.key()==Qt.Key_BracketLeft else 5);event.accept();return
        super().keyPressEvent(event)

    def hide_brush_cursor(self):
        if self.brush_cursor is not None:self.scene().removeItem(self.brush_cursor);self.brush_cursor=None

    def set_mask_radius(self,radius):
        self.mask_radius=radius
        if self.brush_position is not None:self.draw_brush_cursor(self.brush_position)

    def draw_brush_cursor(self,pos):
        self.hide_brush_cursor();self.brush_position=pos
        if self.tool!='mask_brush':return
        center=self.mapToScene(pos);w,h=self.image_size;dw,dh=self.document_size
        rx=getattr(self,'mask_radius',40)*w/dw;ry=getattr(self,'mask_radius',40)*h/dh
        pen=QPen(QColor('#ffffff'),1);pen.setCosmetic(True)
        self.brush_cursor=self.scene().addEllipse(QRectF(center.x()-rx,center.y()-ry,2*rx,2*ry),pen)
        self.brush_cursor.setZValue(130)

    def leaveEvent(self,event):
        self.hide_brush_cursor();self.brush_position=None;super().leaveEvent(event)

    def drawBackground(self,painter,rect):
        super().drawBackground(painter,rect)
        if self.image_item.pixmap().isNull():return
        tile=QPixmap(24,24);tile.fill(QColor('#333337'))
        brush_painter=QPainter(tile);brush_painter.fillRect(0,0,12,12,QColor('#414146'));brush_painter.fillRect(12,12,12,12,QColor('#414146'));brush_painter.end()
        painter.fillRect(self.image_item.boundingRect(),QBrush(tile))

    def raw_normalized(self,pos):
        point=self.mapToScene(pos);w,h=self.image_size
        return [point.x()/w,point.y()/h]

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton and self.tool=='color_select':
            point=self.raw_normalized(event.pos())
            if all(0<=v<=1 for v in point):self.colorPicked.emit(point)
            event.accept();return
        if event.button()==Qt.LeftButton and self.tool in ('select_rect','lasso','mask_brush'):
            self.edit_points=[self.normalized(event.pos())]
            if self.tool=='mask_brush':self.maskPreview.emit(list(self.edit_points))
            event.accept();return
        if event.button()==Qt.LeftButton and self.tool=='transform' and self.outline_points:
            w,h=self.image_size
            for i,(x,y) in enumerate(self.outline_points):
                p=self.mapFromScene(QPointF(x*w,y*h))
                if (p-event.pos()).manhattanLength()<14:
                    self.resize_corner=i;self.resize_start=event.pos();self.drag_target=None
                    self.moveDragged.emit([0.,0.]);event.accept();return  # start preparing the drag picture now
        if event.button()==Qt.LeftButton and self.tool in ('move','transform'):
            nx,ny=self.raw_normalized(event.pos());dw,dh=self.document_size;x,y=nx*dw,ny*dh
            picked=None
            for layer in reversed(self.document_layers):
                if not layer['visible'] or layer['locked'] or layer['kind']=='adjustment':continue
                from core.layer_geometry import layer_matrix,map_points
                import numpy as np
                try:lx,ly=map_points(np.linalg.inv(layer_matrix(layer)),[[x,y]])[0]
                except ValueError:continue
                if 0<=lx<=layer['width'] and 0<=ly<=layer['height']:
                    if layer['kind']=='ellipse' and (lx/layer['width']-.5)**2+(ly/layer['height']-.5)**2>.25:continue  # outside the oval
                    picked=layer['id'];break
            self.layerPicked.emit(picked);self.press_picked=picked
            super().mousePressEvent(event)
            self.move_start=self.raw_normalized(event.pos()) if picked else None
            if picked is None:self.points=[]
            else:self.drag_offset=(0.,0.);self.moveDragged.emit([0.,0.])  # start preparing the drag picture now
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        self.draw_brush_cursor(event.pos())
        if getattr(self,'edit_points',[]):
            point=self.normalized(event.pos())
            if len(self.edit_points)<1999 and point!=self.edit_points[-1]:self.edit_points.append(point)
            if self.tool=='mask_brush':
                self.maskPreview.emit(list(self.edit_points));event.accept();return
            if self.overlay is not None:self.scene().removeItem(self.overlay)
            w,h=self.image_size;path=QPainterPath()
            if self.tool=='select_rect':
                a,b=self.edit_points[0],point
                path.addRect(QRectF(QPointF(a[0]*w,a[1]*h),QPointF(b[0]*w,b[1]*h)).normalized())
            else:
                path.moveTo(QPointF(self.edit_points[0][0]*w,self.edit_points[0][1]*h))
                for x,y in self.edit_points[1:]:path.lineTo(x*w,y*h)
            pen=QPen(QColor('#ffffff'),0,Qt.DashLine)
            if self.tool=='mask_brush':
                pen=QPen(QColor(240,100,100,140),2*getattr(self,'mask_radius',40)*w/self.document_size[0],Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin)
            self.overlay=self.scene().addPath(path,pen);self.overlay.setZValue(120)
            event.accept();return
        if self.resize_corner is not None:
            target=self.corner_target(event.pos())
            if target:self.reshape_outline(target)
            if getattr(self,'projective_handles',False):
                points=[list(p) for p in self.outline_points];points[self.resize_corner]=self.raw_normalized(event.pos())
                if self.overlay is not None:self.scene().removeItem(self.overlay);self.overlay=None
                from core.layer_geometry import corner_matrix
                dw,dh=self.document_size
                valid=True
                try:corner_matrix([[x*dw,y*dh] for x,y in self.outline_points],[[x*dw,y*dh] for x,y in points])
                except ValueError:valid=False
                w,h=self.image_size;path=QPainterPath();path.addPolygon(QPolygonF([QPointF(x*w,y*h) for x,y in points]));path.closeSubpath()
                pen=QPen(QColor('#bcb4ef' if valid else '#f27676'),1,Qt.DashLine);pen.setCosmetic(True)
                self.overlay=self.scene().addPath(path,pen);self.overlay.setZValue(120)
            self.setCursor(Qt.SizeFDiagCursor);event.accept();return
        if getattr(self,'move_start',None) is not None and self.points:
            offset=self.move_offset(event.pos(),event.modifiers())
            self.shift_outline(*offset);self.moveDragged.emit(offset);event.accept();return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        if event.button()==Qt.LeftButton and getattr(self,'edit_points',[]):
            points=self.edit_points+[self.normalized(event.pos())];self.cancel_gesture()
            if self.tool=='mask_brush':self.maskPainted.emit(points)
            else:
                if self.tool=='select_rect':
                    a,b=points[0],points[-1];points=[a,[b[0],a[1]],b,[a[0],b[1]]]
                # A click/line is not a selection; keep the preceding selection.
                if len(points)>=3 and abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]+points[:1])))>1e-7:
                    self.areaSelected.emit(points)
            event.accept();return
        if self.resize_corner is not None:
            corner=self.resize_corner;point=self.raw_normalized(event.pos())
            moved=(event.pos()-getattr(self,'resize_start',event.pos())).manhattanLength()>=3
            self.resize_corner=None;self.unsetCursor();self.moveDragged.emit(None)
            if self.overlay is not None:self.scene().removeItem(self.overlay);self.overlay=None
            if moved:self.cornerResized.emit(corner,point)  # the committed render replaces the drag picture
            else:self.clear_drag_layers();self.reshape_outline(self.outline_points)
            event.accept();return
        if event.button()==Qt.LeftButton and self.tool in ('move','transform'):
            start,self.move_start=getattr(self,'move_start',None),None
            if start is None or not self.points:
                self.points=[];event.accept();return
            offset=[0.,0.]
            if (event.pos()-self.mapFromScene(QPointF(start[0]*self.image_size[0],start[1]*self.image_size[1]))).manhattanLength()>=2:
                self.move_start=start;offset=self.move_offset(event.pos(),event.modifiers());self.move_start=None
            self.moveDragged.emit(None)
            if offset==[0.,0.]:
                self.points=[];self.shift_outline(0,0);self.clear_drag_layers();self.layerClicked.emit(getattr(self,'press_picked',None));event.accept();return
            self.points=[start,[start[0]+offset[0],start[1]+offset[1]]]
        super().mouseReleaseEvent(event)
