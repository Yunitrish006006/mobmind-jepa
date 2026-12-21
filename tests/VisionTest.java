package nano;

import java.util.Random;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

// No server or world needed. Compare both prefilters to the native clipper.
public final class VisionTest {
    public static void main(String[] args){
        var random=new Random(31608);
        int checked=0,skipped=0,hits=0;
        for(int rays:new int[]{5,9,15}){
            int[] slots=Vision.slots(rays);
            for(int trial=0;trial<300;trial++){
                double x=trial%2==0?0:29_999_972;
                Vec3 origin=new Vec3(x,67,-x);
                float pitch=trial%2==0?0:random.nextFloat()*180-90;
                float yaw=trial%3==0?0:random.nextFloat()*360-180;
                Vision.Bounds union=new Vision.Bounds();
                union.reset(origin);
                Vec3[] destinations=new Vec3[15];
                int sampled=0;
                for(int r=0;r<15;r++){
                    if(slots!=null && slots[r]!=r)continue;
                    Vec3 dir=Vec3.directionFromRotation(pitch+(r/5-1)*30,yaw+(r%5-2)*30);
                    Vec3 end=origin.add(dir.x*12,dir.y*12,dir.z*12);
                    assert end.equals(origin.add(dir.scale(12)));
                    union.extend(end);
                    destinations[r]=end;
                    sampled++;
                }
                assert sampled==rays && destinations[7]!=null;
                for(int r=0;r<15;r++){
                    Vec3 end=destinations[slots==null?r:slots[r]];
                    assert end!=null;
                    Vision.Bounds single=new Vision.Bounds();
                    single.reset(origin); single.extend(end);
                    for(int i=0;i<40;i++){
                        double size=i%10==0?6:0.5;
                        Vec3 center=i==0?origin:origin.add(random.nextDouble()*24-12,random.nextDouble()*6-3,random.nextDouble()*24-12);
                        AABB b=new AABB(center,center).inflate(size);
                        boolean reject=!union.overlaps(b) || !single.overlaps(b);
                        if(reject)skipped++;
                        if(b.contains(origin) || b.clip(origin,end).isPresent()){
                            hits++;
                            assert !reject : b;
                        }
                        checked++;
                    }
                }
            }
        }
        // A horizontal edge inside vanilla's clip tolerance still counts.
        Vec3 start=new Vec3(0,0,0), end=new Vec3(0,0,12);
        AABB graze=new AABB(0.00000005,0,5,1,1,6);
        Vision.Bounds bound=new Vision.Bounds();
        bound.reset(start);bound.extend(end);
        assert graze.clip(start,end).isPresent() && bound.overlaps(graze);
        assert skipped>0 && hits>0;
        // A cow at y=190 has a horizontal view above the wolf. None of its
        // nine original rays sees the low body at three blocks on flat ground.
        Vec3 eye=new Vec3(.5,191.3,.5);
        AABB wolf=new AABB(.2,190,3.2,.8,190.85,3.8);
        Vec3 center=wolf.getCenter();
        Vision.Bounds flat=new Vision.Bounds();
        flat.reset(eye);
        for(int r=0;r<15;r++){
            if(Vision.slots(9)[r]!=r)continue;
            Vec3 endRay=eye.add(Vec3.directionFromRotation((r/5-1)*30,(r%5-2)*30).scale(12));
            assert wolf.clip(eye,endRay).isEmpty();
            if(r/5==1)flat.extend(endRay);
        }
        assert !flat.overlaps(wolf);
        flat.includeCloseRange(eye);
        assert flat.overlaps(wolf);
        assert Vision.inFocus(eye,center,0,0);
        assert Vision.inFocus(eye,center,359,0);
        assert Vision.inFocus(eye,center,55,0);
        assert !Vision.inFocus(eye,center,65,0);
        assert !Vision.inFocus(eye,center,180,0);
        assert !Vision.inFocus(eye,center,0,-25);
        assert !Vision.inFocus(eye,center.add(0,0,2),0,0);
        assert !Vision.inFocus(eye,eye,0,0);
        assert Vision.inFocus(eye,eye.add(0,0,4),0,0);
        assert !Vision.inFocus(eye,eye.add(0,0,4.01),0,0);
        System.out.println("Vision broad phase checked="+checked+" native_hits="+hits+" skipped="+skipped);
    }
}
