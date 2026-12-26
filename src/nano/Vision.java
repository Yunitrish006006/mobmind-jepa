package nano;

import java.util.Arrays;
import java.util.List;
import java.util.function.IntFunction;
import java.util.function.IntPredicate;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.animal.wolf.Wolf;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.*;
import net.minecraft.world.phys.*;

final class Vision {
    // The experimental distance ordering remains separate from the default
    // encounter-order traversal. "off" restores its full-length prefilter.
    private static final boolean DEPTH_BANDS=Boolean.getBoolean("jepa.depthBands");
    private static final boolean OCCLUSION=!"off".equals(System.getProperty("jepa.occlusion"));
    static final int OBS = 128, ACT = 16;
    // Index of the closest sampled direction for each slot of the original model.
    private static final int[] FIVE={5,6,7,8,9,5,6,7,8,9,5,6,7,8,9};
    private static final int[] NINE={0,2,2,2,4,5,7,7,7,9,10,12,12,12,14};
    static final class Sight {
        LivingEntity target;
        Herd.Contacts contacts;
        int priority,focusRays,groundRays,pruned;
        double distance,foodDistance;
        BlockPos food,followFood;
        boolean seekFood,preferNearFood,followPlant,focused;
        Places.Site checkSite,emptySite;
        int sweepPitch;
        void clear(){
            if(contacts!=null)contacts.clear();
            emptySite=null;focused=false;target=null;food=null;
            priority=focusRays=groundRays=pruned=0;
            distance=foodDistance=Double.POSITIVE_INFINITY;
        }
        // Grazing reach is measured from the feet to the block center. Two
        // rays hitting different points on a flat surface may have equal length.
        double foodScore(Vec3 feet,BlockPos pos,double rayDistance){
            return preferNearFood?Vec3.atCenterOf(pos).distanceToSqr(feet):rayDistance;
        }
        void see(Species self, LivingEntity e,double d) {
            int p=self.fears(e.getType()) && !(e instanceof Wolf wolf && wolf.isTame())?4:self.hunts(e.getType())?3:self.follows(e.getType())?2:1;
            if(p==2 && contacts!=null)contacts.see(e,d);
            if(p>priority || (p==priority && d<distance)){target=e;priority=p;distance=d;}
        }
    }
    // AABB.clip accepts grazing hits within 1e-7. Keep both broad phases
    // conservative, including horizontal rays with a zero-height extent.
    static final class Bounds implements Predicate<Entity> {
        private static final double PAD=1e-6;
        private final boolean direct;
        Bounds(){this(true);}
        Bounds(boolean direct){this.direct=direct;}

        // Store padded limits once per segment, not six additions for every
        // nearby box. Adding a fixed pad preserves the min/max ordering.
        private double x0,y0,z0,x1,y1,z1;
        void reset(Vec3 origin){
            x0=origin.x-PAD;y0=origin.y-PAD;z0=origin.z-PAD;
            x1=origin.x+PAD;y1=origin.y+PAD;z1=origin.z+PAD;
        }
        void extend(Vec3 end){
            x0=Math.min(x0,end.x-PAD);y0=Math.min(y0,end.y-PAD);z0=Math.min(z0,end.z-PAD);
            x1=Math.max(x1,end.x+PAD);y1=Math.max(y1,end.y+PAD);z1=Math.max(z1,end.z+PAD);
        }
        // Use the actual block hit distance, even for a custom outline whose
        // reported hit is off-axis. The model directions are only approximately
        // unit length. PAD covers rounding here as well as native edge grazes.
        void ray(Vec3 eye,Vec3 end,double limitSqr){
            double lengthSqr=eye.distanceToSqr(end);
            if(!(limitSqr<lengthSqr)){
                segment(eye,end);
                return;
            }
            double t=Math.sqrt(limitSqr/lengthSqr);
            segment(eye,eye.x+(end.x-eye.x)*t,eye.y+(end.y-eye.y)*t,eye.z+(end.z-eye.z)*t);
        }
        void segment(Vec3 eye,Vec3 point){
            segment(eye,point.x,point.y,point.z);
        }
        private void segment(Vec3 eye,double x,double y,double z){
            x0=Math.min(eye.x,x)-PAD;y0=Math.min(eye.y,y)-PAD;z0=Math.min(eye.z,z)-PAD;
            x1=Math.max(eye.x,x)+PAD;y1=Math.max(eye.y,y)+PAD;z1=Math.max(eye.z,z)+PAD;
        }
        // The five horizontal rays alone would exclude low bodies and any
        // potential occluder between the cow and the extra aim point.
        void includeCloseRange(Vec3 eye){
            x0=Math.min(x0,eye.x-4-PAD);y0=Math.min(y0,eye.y-4-PAD);z0=Math.min(z0,eye.z-4-PAD);
            x1=Math.max(x1,eye.x+4+PAD);y1=Math.max(y1,eye.y+4+PAD);z1=Math.max(z1,eye.z+4+PAD);
        }
        @Override public boolean test(Entity e){
            return (e instanceof LivingEntity || e instanceof ItemEntity) && overlaps(e.getBoundingBox());
        }
        boolean overlaps(AABB target){
            // Other mods can customize the native intersection method.
            if(!direct)return target.intersects(x0,y0,z0,x1,y1,z1);
            // Intentional boolean &: evaluate the four horizontal comparisons
            // together to avoid unpredictable branches in dense herds. Retain
            // AABB's strict inequalities and skip height after a rejection.
            return (target.minX<x1 & target.maxX>x0 & target.minZ<z1 & target.maxZ>z0)
                && target.minY<y1 && target.maxY>y0;
        }
    }
    // Owned by one observation. Neither entity flags nor positions survive
    // a decision or cross over to a different observer.
    static final class Scan {
        private static final int MIN_COUNT=16;
        private static final double[] LOWER_SQR={0,4,16,64};
        private final Vec3 eye;
        private final IntFunction<AABB> boxes;
        private final IntPredicate visible;
        private final byte[] visibility;
        private final int[] links;
        private final int size;
        double distanceSqr;
        int pruned;

        Scan(Vec3 eye,int size,IntFunction<AABB> boxes,IntPredicate visible){
            this.eye=eye;
            this.size=size;
            this.boxes=boxes;
            this.visible=visible;
            visibility=new byte[size];
            if(size<MIN_COUNT){
                links=null;
                return;
            }
            // Heads follow the next-index entries in one array. Prepend
            // backwards to keep encounter order, including hits at the eye.
            links=new int[size+LOWER_SQR.length];
            Arrays.fill(links,size,links.length,-1);
            for(int i=size-1;i>=0;i--){
                double d=boxes.apply(i).distanceToSqr(eye);
                int band=d<4?0:d<16?1:d<64?2:3;
                links[i]=links[size+band];
                links[size+band]=i;
            }
        }
        boolean detectable(int i){
            if(visibility[i]==0)visibility[i]=(byte)(visible.test(i)?1:-1);
            return visibility[i]>0;
        }
        int nearest(Vec3 end,double limitSqr,Bounds bounds){
            bounds.segment(eye,end);
            distanceSqr=limitSqr;
            int winner=-1,visited=0;
            int bands=links==null?1:LOWER_SQR.length;
            for(int band=0;band<bands;band++){
                // Vanilla accepts grazes up to 1e-7 outside a face. Leave
                // slack in squared distance over the 12-block segment.
                if(LOWER_SQR[band]>distanceSqr+1e-5)break;
                int first=links==null?0:links[size+band];
                for(int i=first;i>=0 && i<size && distanceSqr>0;i=links==null?i+1:links[i]){
                    visited++;
                    if(visibility[i]<0)continue;
                    var box=boxes.apply(i);
                    if(!bounds.overlaps(box))continue;
                    // Shorten only the broad phase. Keep vanilla's full
                    // segment for grazing intersections and endpoint ties.
                    var point=box.contains(eye)?eye:box.clip(eye,end).orElse(null);
                    if(point==null)continue;
                    double d=eye.distanceToSqr(point);
                    // A block wins ties. Equal entity hits use original list order.
                    if((d<distanceSqr || (d==distanceSqr && i<winner)) && detectable(i)){
                        distanceSqr=d;
                        winner=i;
                        bounds.segment(eye,point);
                    }
                }
            }
            pruned+=size-visited;
            return winner;
        }
    }

    private static boolean visible(Entity e){
        return !e.isSpectator() && !e.isInvisible() && e.isAlive();
    }

    private static boolean detectable(Entity entity,byte[] visibility,int index){
        if(visibility[index]==0)visibility[index]=(byte)(visible(entity)?1:-1);
        return visibility[index]>0;
    }

    // A supplementary rule-only check inside the original field of view.
    // Select by center, then require a clear path to a sampled point.
    static boolean inFocus(Vec3 eye,Vec3 aim,float yaw,float pitch){
        return inView(eye,aim,yaw,pitch,16);
    }
    static boolean inView(Vec3 eye,Vec3 aim,float yaw,float pitch,double rangeSquared){
        double dx=aim.x-eye.x,dy=aim.y-eye.y,dz=aim.z-eye.z;
        double horizontal=dx*dx+dz*dz;
        if(horizontal==0 || horizontal+dy*dy>rangeSquared)return false;
        double angle=Math.toRadians(yaw);
        double forward=dz*Math.cos(angle)-dx*Math.sin(angle);
        if(forward<=0 || 4*forward*forward<horizontal)return false;
        return Math.abs(Math.toDegrees(Math.atan2(-dy,Math.sqrt(horizontal)))-pitch)<=30;
    }
    // A single downward glance at a previously seen surface as it passes
    // below the normal rays. Keep the same yaw limits and occlusion checks.
    static boolean grazingView(Vec3 eye,Vec3 top,float yaw,float pitch){
        return top.y<eye.y && inView(eye,top,yaw,pitch+30,9);
    }
    private static void focusWolf(ServerLevel level,LivingEntity actor,Vec3 eye,float yaw,float pitch,
                                  List<Entity> near,byte[] visibility,Sight sight,Bounds bounds){
        Wolf wolf=null;
        Vec3 aim=null;
        double best=Double.POSITIVE_INFINITY;
        for(int i=0;i<near.size();i++){
            if(!(near.get(i) instanceof Wolf other) || other.isTame())continue;
            Vec3 point=other.getBoundingBox().getCenter();
            double distance=eye.distanceToSqr(point);
            if(distance>=best || !inFocus(eye,point,yaw,pitch) || !detectable(other,visibility,i))continue;
            best=distance;wolf=other;aim=point;
        }
        if(wolf==null)return;
        // Most wolves need one check. Only probe the sides and upper body
        // when the center is occluded. Keep every probe inside the same FOV.
        for(int sample=0;sample<4;sample++){
            Vec3 point=focusPoint(eye,aim,wolf.getBoundingBox(),sample);
            if(sample!=0 && !inFocus(eye,point,yaw,pitch))continue;
            sight.focusRays++;
            if(occluded(eye,point,wolf,near,visibility,bounds))continue;
            var hit=level.clip(new ClipContext(eye,point,ClipContext.Block.OUTLINE,ClipContext.Fluid.ANY,actor));
            if(hit.getType()!=HitResult.Type.MISS)continue;
            sight.see(Species.COW,wolf,best);
            sight.focused=true;
            return;
        }
    }
    static Vec3 focusPoint(Vec3 eye,Vec3 center,AABB box,int sample){
        if(sample==0)return center;
        if(sample==3)return center.add(0,box.getYsize()*.4,0);
        double dx=center.x-eye.x,dz=center.z-eye.z;
        double offset=(sample==1?-.4:.4)*Math.min(box.getXsize(),box.getZsize())/Math.sqrt(dx*dx+dz*dz);
        return center.add(offset*dz,0,-offset*dx);
    }
    private static boolean occluded(Vec3 eye,Vec3 point,Entity ignored,List<Entity> near,byte[] visibility,Bounds bounds){
        bounds.segment(eye,point);
        for(int i=0;i<near.size();i++){
            var e=near.get(i);
            if(e==ignored || visibility[i]<0)continue;
            var box=e.getBoundingBox();
            if(bounds.overlaps(box) && (box.contains(eye) || box.clip(eye,point).isPresent()) && detectable(e,visibility,i))return true;
        }
        return false;
    }

    // A remembered site only permits negative evidence from close range.
    // While walking to a seen block we can re-observe it at normal range.
    // Neither case permits a lookup through a wall, a body or a fluid.
    private static void checkPatch(ServerLevel level,LivingEntity actor,Vec3 eye,Vec3 top,
                                   List<Entity> near,byte[] visibility,Sight sight,Bounds bounds){
        if(occluded(eye,top,null,near,visibility,bounds))return;
        var hit=level.clip(new ClipContext(eye,top,ClipContext.Block.OUTLINE,ClipContext.Fluid.ANY,actor));
        var pos=hit.getBlockPos();
        if(hit.getType()!=HitResult.Type.BLOCK || !pos.equals(BlockPos.containing(top)))return;
        var state=level.getBlockState(pos);
        if(!state.getFluidState().isEmpty())return;
        if(sight.followFood!=null){
            if(Species.COW.food(state)){
                sight.food=pos;
                sight.foodDistance=sight.foodScore(actor.position(),pos,eye.distanceToSqr(hit.getLocation()));
            }
        }else if(!Species.COW.food(state))sight.emptySite=sight.checkSite;
    }

    // One rule-only fan between the horizontal and downward model rays.
    // No remembered coordinates are passed to the ray caster.
    private static final int[] GROUND_ANGLES={0,-30,30,-60,60};
    private static void sweepGround(ServerLevel level,LivingEntity actor,Vec3 eye,Vec3[] ends,
                                    List<Entity> near,byte[] visibility,Sight sight,Bounds bounds){
        for(Vec3 end:ends){
            sight.groundRays++;
            var hit=level.clip(new ClipContext(eye,end,ClipContext.Block.OUTLINE,ClipContext.Fluid.ANY,actor));
            if(hit.getType()!=HitResult.Type.BLOCK)continue;
            var state=level.getBlockState(hit.getBlockPos());
            if(!state.getFluidState().isEmpty() || !Species.COW.food(state))continue;
            double d=sight.foodScore(actor.position(),hit.getBlockPos(),eye.distanceToSqr(hit.getLocation()));
            if(d>=sight.foodDistance || occluded(eye,hit.getLocation(),null,near,visibility,bounds))continue;
            sight.food=hit.getBlockPos();
            sight.foodDistance=d;
        }
    }
    static int[] slots(int rays){
        return switch(rays){
            case 15 -> null;
            case 9 -> NINE;
            case 5 -> FIVE;
            default -> throw new IllegalArgumentException("expected 5, 9 or 15 rays");
        };
    }
    static boolean read(ServerLevel level,LivingEntity actor,float[] out){
        return read(level,actor,out,null,null,15,null);
    }
    static boolean read(ServerLevel level,LivingEntity actor,float[] out,Species self,Sight sight){
        return read(level,actor,out,self,sight,self==null?15:self.rays,null);
    }
    static boolean read(ServerLevel level, LivingEntity actor, float[] out, Species self, Sight sight, int rays, SpatialCache spatial) {
        if(sight!=null)sight.clear();
        int[] map=slots(self==null?15:Math.min(self.rays,rays));
        int bx=actor.getBlockX(),bz=actor.getBlockZ();
        var source=level.getChunkSource();
        for(int x=(bx-12)>>4;x<=(bx+12)>>4;x++)
            for(int z=(bz-12)>>4;z<=(bz+12)>>4;z++)
                if(source.getChunkNow(x,z)==null)return false;
        Arrays.fill(out,0);
        Vec3 eye=actor.getEyePosition();
        float pitch=actor.getXRot(),yaw=actor.getYRot();
        // Keep the original section query: a large body's anchor may be
        // outside the sampled envelope even when its hitbox crosses a ray.
        Vec3[] ends=new Vec3[15];
        Bounds bounds=new Bounds(spatial!=null && spatial.baseOnly);
        bounds.reset(eye);
        for(int r=0;r<15;r++){
            if(map!=null && map[r]!=r)continue;
            Vec3 dir=Vec3.directionFromRotation(pitch+(r/5-1)*30,yaw+(r%5-2)*30);
            ends[r]=eye.add(dir.x*12,dir.y*12,dir.z*12);
            bounds.extend(ends[r]);
        }
        boolean focus=self==Species.COW && sight!=null;
        if(focus)bounds.includeCloseRange(eye);
        Vec3 patch=null;
        if(focus && sight.seekFood && (sight.followFood!=null || sight.checkSite!=null)){
            var site=sight.checkSite;
            boolean following=sight.followFood!=null;
            // A short plant's outline ends below the block's top face.
            // Choose the aim point using only the previous observation.
            Vec3 top=following?Vec3.atCenterOf(sight.followFood).add(0,sight.followPlant?0:.499,0)
                :new Vec3(site.x()+.5,site.y()+.999,site.z()+.5);
            if(inView(eye,top,yaw,pitch,following?144:16)
                || following && sight.preferNearFood && grazingView(eye,top,yaw,pitch)){
                patch=top;
                bounds.extend(top);
            }
        }
        Vec3[] ground=null;
        if(focus && sight.sweepPitch>0 && sight.seekFood){
            ground=new Vec3[GROUND_ANGLES.length];
            for(int i=0;i<ground.length;i++){
                var dir=Vec3.directionFromRotation(pitch+sight.sweepPitch,yaw+GROUND_ANGLES[i]);
                ground[i]=eye.add(dir.scale(12));
                bounds.extend(ground[i]);
            }
        }
        var area=actor.getBoundingBox().inflate(12);
        var near=spatial==null?level.getEntities(actor,area,bounds):spatial.query(level,actor,area,bounds);
        Scan scan=DEPTH_BANDS?new Scan(eye,near.size(),i->near.get(i).getBoundingBox(),i->visible(near.get(i))):null;
        byte[] visibility=scan==null?new byte[near.size()]:scan.visibility;
        for(int r=0;r<15;r++){
            Vec3 end=ends[r];
            if(end==null)continue;
            LivingEntity visible=null;
            var hit=level.clip(new ClipContext(eye,end,ClipContext.Block.OUTLINE,ClipContext.Fluid.ANY,actor));
            boolean blocked=hit.getType()!=HitResult.Type.MISS;
            double d=blocked?eye.distanceToSqr(hit.getLocation()):144;
            int kind=0;
            if(scan==null){
                if(OCCLUSION && blocked && !near.isEmpty())bounds.ray(eye,end,d);
                else bounds.segment(eye,end);
                for(int n=0;n<near.size() && d>0;n++){
                    if(visibility[n]<0)continue;
                    var target=near.get(n);
                    var box=target.getBoundingBox();
                    if(!bounds.overlaps(box))continue;
                    var point=box.contains(eye)?eye:box.clip(eye,end).orElse(null);
                    if(point==null)continue;
                    double distance=eye.distanceToSqr(point);
                    if(distance<d && detectable(target,visibility,n)){
                        d=distance;
                        kind=target instanceof ItemEntity?6:5;
                        visible=target instanceof LivingEntity living?living:null;
                        // Only tighten this ray after a visible hit. Other
                        // rays can still see past either side of the body.
                        // Always give AABB.clip the original endpoints.
                        if(OCCLUSION)bounds.segment(eye,point);
                    }
                }
            }else{
                int winner=scan.nearest(end,d,bounds);
                d=scan.distanceSqr;
                if(winner>=0){
                    var target=near.get(winner);
                    kind=target instanceof ItemEntity?6:5;
                    if(target instanceof LivingEntity living)visible=living;
                }
            }
            if(kind==0 && blocked){
                var pos=hit.getBlockPos();
                var s=level.getBlockState(pos);
                var b=s.getBlock();
                var fluid=s.getFluidState();
                if(fluid.is(FluidTags.WATER))kind=3;
                else if(fluid.is(FluidTags.LAVA))kind=4;
                else if(b instanceof DoorBlock || b instanceof LeverBlock || b instanceof ButtonBlock
                    || b instanceof ChestBlock || b instanceof CraftingTableBlock || b instanceof TrapDoorBlock)kind=2;
                else kind=1;
                if(sight!=null && sight.seekFood && kind==1 && self.food(s)){
                    double score=sight.foodScore(actor.position(),pos,d);
                    if(score<sight.foodDistance){
                        sight.food=pos;sight.foodDistance=score;
                    }
                }
            }
            if(sight!=null && visible!=null)sight.see(self,visible,d);
            out[r*8]=(float)(Math.sqrt(d)/12);
            out[r*8+1+kind]=1;
        }
        if(sight!=null && scan!=null)sight.pruned=scan.pruned;
        if(focus && sight.priority<4)focusWolf(level,actor,eye,yaw,pitch,near,visibility,sight,bounds);
        if(patch!=null && sight.priority<4 && (sight.food==null
            || sight.preferNearFood && sight.followFood!=null && !sight.followFood.equals(sight.food)
                && Vec3.atCenterOf(sight.followFood).distanceToSqr(actor.position())<=sight.foodDistance))
            checkPatch(level,actor,eye,patch,near,visibility,sight,bounds);
        if(ground!=null && sight.food==null && sight.priority<4)
            sweepGround(level,actor,eye,ground,near,visibility,sight,bounds);
        if(map!=null)for(int r=0;r<15;r++)if(map[r]!=r)System.arraycopy(out,map[r]*8,out,r*8,8);
        var v=actor.getDeltaMovement();
        out[120]=(float)v.x;out[121]=(float)v.y;out[122]=(float)v.z;
        out[123]=actor.getHealth()/actor.getMaxHealth();
        out[124]=actor.onGround()?1:0;
        out[125]=actor.isInWater()?1:0;
        out[126]=pitch/90;
        out[127]=actor.hurtTime>0?1:0;
        return true;
    }
}
