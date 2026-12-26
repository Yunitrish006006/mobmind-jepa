package nano;

import java.util.Random;
import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

// No server or world needed. Compare both prefilters to the native clipper.
public final class VisionTest {
    // The previous broad phase added the tolerance after all min/max calls.
    // Probe each face at and one representable value either side of that limit.
    static void checkFaces(Vision.Bounds bounds,AABB raw){
        AABB expected=raw.inflate(1e-6);
        Vec3 center=raw.getCenter();
        for(int axis=0;axis<3;axis++){
            double lo=axis==0?expected.minX:axis==1?expected.minY:expected.minZ;
            double hi=axis==0?expected.maxX:axis==1?expected.maxY:expected.maxZ;
            for(double edge:new double[]{lo,hi}){
                for(double p:new double[]{Math.nextDown(edge),edge,Math.nextUp(edge)}){
                    Vec3 point=new Vec3(axis==0?p:center.x,axis==1?p:center.y,axis==2?p:center.z);
                    AABB target=new AABB(point,point);
                    assert bounds.overlaps(target)==target.intersects(expected) : target+" vs "+expected;
                }
            }
        }
    }

    static void paddingTest(boolean direct){
        var bounds=new Vision.Bounds(direct);
        for(double x:new double[]{0,1e-6,-1e-6,3.9999999,29_999_960,-29_999_960}){
            Vec3 eye=new Vec3(x,64,-x),end=eye.add(-9,0,6);
            bounds.segment(eye,end);
            checkFaces(bounds,new AABB(eye,end));
            bounds.ray(eye,end,eye.distanceToSqr(end)/4);
            checkFaces(bounds,new AABB(eye,eye.add(-4.5,0,3)));
            bounds.reset(eye);
            bounds.extend(end);
            bounds.includeCloseRange(eye);
            bounds.extend(eye.add(7,-8,0));
            checkFaces(bounds,new AABB(eye.add(-9,-8,-4),eye.add(7,4,6)));
        }
    }

    // Drive the two broad phases in native order. Even rejected candidates
    // go through vanilla clipping here so a missed nearer hit fails the test.
    static final class Occlusion {
        final Vision.Bounds full=new Vision.Bounds(), shortened=new Vision.Bounds();
        int rays,oldClips,newClips;
        int check(Vec3 eye,Vec3 end,double blockSqr,AABB[] boxes,boolean[] visible,boolean[] hidden){
            rays++;
            full.segment(eye,end);
            if(Double.isFinite(blockSqr))shortened.ray(eye,end,blockSqr);
            else shortened.segment(eye,end);
            double best=Double.isFinite(blockSqr)?blockSqr:144;
            int winner=-1;
            for(int i=0;i<boxes.length && best>0;i++){
                if(hidden[i])continue;
                AABB box=boxes[i];
                boolean before=full.overlaps(box),after=shortened.overlaps(box);
                boolean inside=box.contains(eye);
                if(!inside && before)oldClips++;
                if(!inside && after)newClips++;
                Vec3 point=inside?eye:box.clip(eye,end).orElse(null);
                if(point==null || eye.distanceToSqr(point)>=best)continue;
                assert before && after : "missed "+box+" from "+eye+" to "+end+" at "+best;
                if(!visible[i]){
                    hidden[i]=true;
                    continue;
                }
                winner=i;
                best=eye.distanceToSqr(point);
                shortened.segment(eye,point);
            }
            return winner;
        }
    }

    static void occlusionTest(){
        var random=new Random(715);
        var test=new Occlusion();
        for(int trial=0;trial<1000;trial++){
            double x=trial%2==0?0:29_999_960;
            Vec3 eye=new Vec3(x,67,-x);
            float yaw=random.nextFloat()*360-180,pitch=random.nextFloat()*180-90;
            AABB[] boxes=new AABB[64];
            boolean[] visible=new boolean[boxes.length],hidden=new boolean[boxes.length];
            for(int i=0;i<boxes.length;i++){
                Vec3 center=eye.add(Vec3.directionFromRotation(pitch+random.nextFloat()*90-45,
                    yaw+random.nextFloat()*150-75).scale(random.nextDouble()*11+.8));
                boxes[i]=new AABB(center,center).inflate(i%17==0?1.5:.45);
                visible[i]=random.nextInt(5)!=0;
            }
            for(int r=0;r<15;r++){
                Vec3 end=eye.add(Vec3.directionFromRotation(pitch+(r/5-1)*30,yaw+(r%5-2)*30).scale(12));
                double blockSqr=r%2==0?Double.POSITIVE_INFINITY:random.nextDouble()*144;
                test.check(eye,end,blockSqr,boxes,visible,hidden);
            }
        }
        assert test.newClips<test.oldClips;
        System.out.println("Vision dense rays="+test.rays+" previous_clips="+test.oldClips+" clips="+test.newClips);

        // Two foreground bodies cover opposite edges of a wide target.
        // The middle ray still sees it. Adding a wall hides only that ray.
        Vec3 eye=Vec3.ZERO,center=new Vec3(0,0,12);
        AABB[] boxes={new AABB(-1,-1,1,-.1,1,2),new AABB(.1,-1,1,1,1,2),
            new AABB(-2,-1,4,2,1,5),new AABB(-2,-1,4,2,1,5)};
        boolean[] visible={true,true,true,true},hidden=new boolean[4];
        test=new Occlusion();
        assert test.check(eye,new Vec3(-3,0,11),144,boxes,visible,hidden)==0;
        assert test.check(eye,new Vec3(3,0,11),144,boxes,visible,hidden)==1;
        assert test.check(eye,center,144,boxes,visible,hidden)==2;
        assert test.check(eye,center,9,boxes,visible,hidden)==-1;
        assert test.newClips==4 && test.oldClips==10;
        assert test.check(eye,center,16,boxes,visible,hidden)==-1;
        boxes[2]=new AABB(5e-8,-1,4,1,1,5);
        assert test.check(eye,center,Math.nextUp(16.0),boxes,visible,hidden)==2;
        visible[0]=false;
        assert test.check(eye,new Vec3(-3,0,11),144,boxes,visible,hidden)==3;
    }

    // Reference deliberately has no prefilter, distance bands or flag cache.
    static int compare(Vision.Scan scan,Vision.Bounds bounds,AABB[] boxes,boolean[] visible,
                       Vec3 eye,Vec3 end,double limit){
        double best=limit;
        int expected=-1;
        for(int i=0;i<boxes.length;i++){
            AABB box=boxes[i];
            Vec3 point=box.contains(eye)?eye:box.clip(eye,end).orElse(null);
            if(point==null || !visible[i])continue;
            double d=eye.distanceToSqr(point);
            if(d<best){best=d;expected=i;}
        }
        int actual=scan.nearest(end,limit,bounds);
        assert actual==expected && scan.distanceSqr==best : actual+" vs "+expected+" at "+end;
        return actual;
    }

    static void depthTest(){
        var random=new Random(73161);
        var bounds=new Vision.Bounds();
        int rays=0,possible=0,pruned=0,previous=0;
        for(int count:new int[]{0,1,15,16,17,64,128}){
            for(int trial=0;trial<400;trial++){
                Vec3 eye=new Vec3(trial%2==0?0:29_999_960,65,-200);
                AABB[] boxes=new AABB[count];
                boolean[] visible=new boolean[count];
                int[] reads=new int[count];
                for(int i=0;i<count;i++){
                    Vec3 center=eye.add(random.nextDouble()*20-10,random.nextDouble()*6-3,random.nextDouble()*12);
                    boxes[i]=new AABB(center,center).inflate(i%13==0?3:.45);
                    visible[i]=random.nextInt(4)!=0;
                }
                var scan=new Vision.Scan(eye,count,i->boxes[i],i->{reads[i]++;return visible[i];});
                for(int r=0;r<15;r++){
                    Vec3 end=eye.add(Vec3.directionFromRotation((r/5-1)*30,(r%5-2)*30).scale(12));
                    double limit=r%3==0?random.nextDouble()*144:144;
                    int index=compare(scan,bounds,boxes,visible,eye,end,limit);
                    // 0.7.2 already stopped at zero distance. Count only
                    // candidates it would actually have visited.
                    previous+=scan.distanceSqr==0?index+1:count;
                    rays++;
                    possible+=count;
                }
                for(int n:reads)assert n<=1;
                pruned+=scan.pruned;
            }
        }
        assert possible-pruned>0 && possible-pruned<previous;
        System.out.println("Vision parity rays="+rays+" candidates="+possible+
            " previous_visits="+previous+" visits="+(possible-pruned)+" pruned="+pruned);

        // Entity 0 and 1 tie on a diagonal, but 1 has a nearer box surface
        // and is visited first. Original order still wins, unless tied with a block.
        Vec3 eye=Vec3.ZERO,end=new Vec3(8,0,8);
        AABB[] boxes=new AABB[32];
        boolean[] visible=new boolean[boxes.length];
        java.util.Arrays.fill(visible,true);
        java.util.Arrays.fill(boxes,new AABB(6,-1,6,7,1,7));
        boxes[0]=new AABB(3,-1,3,4,1,4);
        boxes[1]=new AABB(3,-1,0,4,1,4);
        var scan=new Vision.Scan(eye,boxes.length,i->boxes[i],i->visible[i]);
        assert compare(scan,bounds,boxes,visible,eye,end,144)==0;
        assert scan.pruned==30;
        assert compare(scan,bounds,boxes,visible,eye,end,18)==-1;
        // Hidden foreground, grazing hit on a band boundary, then a fresh
        // scan after a change of visibility and another starting inside a box.
        end=new Vec3(0,0,12);
        boxes[0]=new AABB(-1,-1,1,1,1,2);
        boxes[1]=new AABB(5e-8,-1,4,1,1,5);
        visible[0]=false;
        scan=new Vision.Scan(eye,boxes.length,i->boxes[i],i->visible[i]);
        assert compare(scan,bounds,boxes,visible,eye,end,144)==1;
        visible[0]=true;
        scan=new Vision.Scan(eye,boxes.length,i->boxes[i],i->visible[i]);
        assert compare(scan,bounds,boxes,visible,eye,end,144)==0;
        boxes[2]=boxes[3]=new AABB(-1,-1,-1,1,1,1);
        scan=new Vision.Scan(eye,boxes.length,i->boxes[i],i->visible[i]);
        assert compare(scan,bounds,boxes,visible,eye,end,144)==2;
        assert compare(scan,bounds,boxes,visible,eye,end,0)==-1;
    }

    public static void main(String[] args){
        paddingTest(true);
        paddingTest(false);
        occlusionTest();
        depthTest();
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
        for(int sample=0;sample<4;sample++){
            Vec3 point=Vision.focusPoint(eye,center,wolf,sample);
            assert wolf.contains(point) && Vision.inFocus(eye,point,0,0);
        }
        assert Vision.inFocus(eye,center,0,0);
        assert Vision.inFocus(eye,center,359,0);
        assert Vision.inFocus(eye,center,55,0);
        assert !Vision.inFocus(eye,center,65,0);
        assert !Vision.inFocus(eye,center,180,0);
        assert !Vision.inFocus(eye,center,0,-25);
        assert !Vision.inFocus(eye,center.add(0,0,2),0,0);
        assert !Vision.inFocus(eye,eye,0,0);
        assert Vision.inView(eye,eye.add(0,-1,9),0,0,144);
        assert !Vision.inView(eye,eye.add(0,-1,9),180,0,144);
        assert !Vision.inView(eye,eye.add(0,-1,12),0,0,144);
        assert Vision.inFocus(eye,eye.add(0,0,4),0,0);
        assert !Vision.inFocus(eye,eye.add(0,0,4.01),0,0);
        Vec3 surface=eye.add(0,-1.301,1.4);
        assert !Vision.inView(eye,surface,0,0,144);
        assert Vision.grazingView(eye,surface,0,0);
        assert !Vision.grazingView(eye,surface,65,0);
        assert !Vision.grazingView(eye,surface,180,0);
        assert !Vision.grazingView(eye,eye.add(0,-3,2),0,0);
        assert !Vision.grazingView(eye,eye.add(0,-1.3,.5),0,0);
        assert !Vision.grazingView(eye,eye.add(0,.1,1),0,0);
        var sight=new Vision.Sight();
        Vec3 feet=new Vec3(.5,190,.5);
        var nearGrass=new BlockPos(0,189,1);
        var farGrass=new BlockPos(0,189,2);
        assert sight.foodScore(feet,nearGrass,4)==4;
        assert sight.foodScore(feet,farGrass,4)==4;
        sight.preferNearFood=true;
        assert sight.foodScore(feet,nearGrass,4)==1.25;
        assert sight.foodScore(feet,farGrass,4)==4.25;
        System.out.println("Vision broad phase checked="+checked+" native_hits="+hits+" skipped="+skipped);
    }
}
