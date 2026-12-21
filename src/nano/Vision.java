package nano;

import java.util.Arrays;
import java.util.List;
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
    static final int OBS = 128, ACT = 16;
    // Index of the closest sampled direction for each slot of the original model.
    private static final int[] FIVE={5,6,7,8,9,5,6,7,8,9,5,6,7,8,9};
    private static final int[] NINE={0,2,2,2,4,5,7,7,7,9,10,12,12,12,14};
    static final class Sight {
        LivingEntity target;
        int priority;
        double distance,foodDistance;
        BlockPos food;
        boolean seekFood,focused;
        void clear(){focused=false;target=null;food=null;priority=0;distance=foodDistance=Double.POSITIVE_INFINITY;}
        void see(Species self, LivingEntity e,double d) {
            int p=self.fears(e.getType()) && !(e instanceof Wolf wolf && wolf.isTame())?4:self.hunts(e.getType())?3:self.follows(e.getType())?2:1;
            if(p>priority || (p==priority && d<distance)){target=e;priority=p;distance=d;}
        }
    }
    // AABB.clip accepts grazing hits within 1e-7. Keep both broad phases
    // conservative, including horizontal rays with a zero-height extent.
    static final class Bounds implements Predicate<Entity> {
        private static final double PAD=1e-6;
        private double x0,y0,z0,x1,y1,z1;
        void reset(Vec3 origin){
            x0=x1=origin.x;y0=y1=origin.y;z0=z1=origin.z;
        }
        void extend(Vec3 end){
            x0=Math.min(x0,end.x);y0=Math.min(y0,end.y);z0=Math.min(z0,end.z);
            x1=Math.max(x1,end.x);y1=Math.max(y1,end.y);z1=Math.max(z1,end.z);
        }
        // The five horizontal rays alone would exclude low bodies and any
        // potential occluder between the cow and the extra aim point.
        void includeCloseRange(Vec3 eye){
            x0=Math.min(x0,eye.x-4);y0=Math.min(y0,eye.y-4);z0=Math.min(z0,eye.z-4);
            x1=Math.max(x1,eye.x+4);y1=Math.max(y1,eye.y+4);z1=Math.max(z1,eye.z+4);
        }
        @Override public boolean test(Entity e){
            return (e instanceof LivingEntity || e instanceof ItemEntity) && overlaps(e.getBoundingBox());
        }
        boolean overlaps(AABB target){
            return target.intersects(x0-PAD,y0-PAD,z0-PAD,x1+PAD,y1+PAD,z1+PAD);
        }
    }
    // Index into this scan's candidate list only. Cache a flag lookup after
    // the first possible hit, never across decisions or between observers.
    private static boolean detectable(Entity e,byte[] visibility,int index){
        if(visibility[index]==0)
            visibility[index]=(byte)(!e.isSpectator() && !e.isInvisible() && e.isAlive()?1:-1);
        return visibility[index]>0;
    }

    // A supplementary rule-only check inside the original field of view.
    // Geometry selects at most one aim point. Only a clear ray grants sight.
    static boolean inFocus(Vec3 eye,Vec3 aim,float yaw,float pitch){
        double dx=aim.x-eye.x,dy=aim.y-eye.y,dz=aim.z-eye.z;
        double horizontal=dx*dx+dz*dz;
        if(horizontal==0 || horizontal+dy*dy>16)return false;
        double angle=Math.toRadians(yaw);
        double forward=dz*Math.cos(angle)-dx*Math.sin(angle);
        if(forward<=0 || 4*forward*forward<horizontal)return false;
        return Math.abs(Math.toDegrees(Math.atan2(-dy,Math.sqrt(horizontal)))-pitch)<=30;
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
        var hit=level.clip(new ClipContext(eye,aim,ClipContext.Block.OUTLINE,ClipContext.Fluid.ANY,actor));
        if(hit.getType()!=HitResult.Type.MISS)return;
        bounds.reset(eye);bounds.extend(aim);
        for(int i=0;i<near.size();i++){
            var e=near.get(i);
            if(e==wolf || visibility[i]<0)continue;
            var box=e.getBoundingBox();
            if(bounds.overlaps(box) && (box.contains(eye) || box.clip(eye,aim).isPresent()) && detectable(e,visibility,i))return;
        }
        sight.see(Species.COW,wolf,best);
        sight.focused=true;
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
        return read(level,actor,out,null,null,15);
    }
    static boolean read(ServerLevel level,LivingEntity actor,float[] out,Species self,Sight sight){
        return read(level,actor,out,self,sight,self==null?15:self.rays);
    }
    static boolean read(ServerLevel level, LivingEntity actor, float[] out, Species self, Sight sight, int rays) {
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
        Bounds bounds=new Bounds();
        bounds.reset(eye);
        for(int r=0;r<15;r++){
            if(map!=null && map[r]!=r)continue;
            Vec3 dir=Vec3.directionFromRotation(pitch+(r/5-1)*30,yaw+(r%5-2)*30);
            ends[r]=eye.add(dir.x*12,dir.y*12,dir.z*12);
            bounds.extend(ends[r]);
        }
        boolean focus=self==Species.COW && sight!=null;
        if(focus)bounds.includeCloseRange(eye);
        var near=level.getEntities(actor,actor.getBoundingBox().inflate(12),bounds);
        byte[] visibility=new byte[near.size()];
        for(int r=0;r<15;r++){
            Vec3 end=ends[r];
            if(end==null)continue;
            LivingEntity visible=null;
            var hit=level.clip(new ClipContext(eye,end,ClipContext.Block.OUTLINE,ClipContext.Fluid.ANY,actor));
            boolean blocked=hit.getType()!=HitResult.Type.MISS;
            double d=blocked?eye.distanceToSqr(hit.getLocation()):144;
            int kind=0;
            // Skip allocating precise vanilla clip results for clear misses.
            // Keep the full segment here, then use strict distance for block ties.
            bounds.reset(eye);
            bounds.extend(end);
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
                if(sight!=null && sight.seekFood && kind==1 && d<sight.foodDistance && self.food(s)){
                    sight.food=pos;sight.foodDistance=d;
                }
            }
            if(sight!=null && visible!=null)sight.see(self,visible,d);
            out[r*8]=(float)(Math.sqrt(d)/12);
            out[r*8+1+kind]=1;
        }
        if(focus && sight.priority<4)focusWolf(level,actor,eye,yaw,pitch,near,visibility,sight,bounds);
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
