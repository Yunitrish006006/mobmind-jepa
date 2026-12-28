package nano;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.phys.Vec3;
import nano.Goals.Goal;

// A hungry forager may explore adjacent loaded habitat. Direction comes from
// traversability, never from testing the food table outside the normal search.
final class Migration {
    static final boolean ENABLED=Ecology.ENABLED && !"off".equals(System.getProperty("jepa.migration"));
    private static final Direction[] HEADINGS={Direction.EAST,Direction.NORTH,Direction.WEST,Direction.SOUTH};
    private int missingSince=-1,attemptAt,until,starts,success,steps,probes;
    private Vec3 origin,waypoint;
    private Direction previous;
    static final class Budget {
        private long at;
        private int count;
        boolean admit(long now){
            if(now!=at){at=now;count=0;}
            if(count>=4)return false;
            count++;
            return true;
        }
    }

    static boolean eligible(Species s){
        return ENABLED && s.grazes() && (s.move==Species.Move.LAND || s.move==Species.Move.HOP
            || s.move==Species.Move.WATER || s==Species.TURTLE || s==Species.BEE) && s!=Species.SLIME;
    }
    private static boolean passable(ServerLevel level,BlockPos p,boolean water){
        if(!level.isLoaded(p))return false;
        var block=level.getBlockState(p);
        return water?block.getFluidState().is(FluidTags.WATER) && block.getCollisionShape(level,p).isEmpty():
            block.isAir();
    }
    private Vec3 choose(ServerLevel level,Mob mob,Species s){
        probes++;
        var here=mob.blockPosition();
        boolean wet=mob.isInWater();
        int first=(mob.getId()+probes)&3;
        for(int i=0;i<4;i++){
            Direction dir=HEADINGS[(first+i)&3];
            if(previous!=null && dir==previous.getOpposite() && i<3)continue;
            boolean clear=true;
            for(int d=1;d<=10;d++){
                BlockPos p=here.relative(dir,d);
                if(!passable(level,p,wet)
                    || mob.getBbHeight()>1 && !passable(level,p.above(),wet)
                    || !wet && !s.flies() && !level.getBlockState(p.below()).isFaceSturdy(level,p.below(),Direction.UP)){
                    clear=false;break;
                }
            }
            if(clear){
                previous=dir;
                return Vec3.atBottomCenterOf(here.relative(dir,10));
            }
        }
        previous=null;
        return null;
    }

    void cancel(){
        missingSince=-1;
        waypoint=origin=null;
    }
    Vec3 seek(Nano owner,ServerLevel level,Brain b,boolean searching){
        Mob m=b.bot;
        int now=m.tickCount;
        if(owner.collecting() || m.isBaby() || m.isVehicle() || m.isPassenger()
            || m instanceof TamableAnimal pet && pet.isTame() || b.needs.fatigue()>=7200
            || !(searching || b.goal==Goal.FORAGE || b.goal==Goal.EAT)){
            cancel();return null;
        }
        if(origin!=null){
            progress(m);
            if(now>=until){cancel();attemptAt=now+100;return null;}
        }
        if(!searching){missingSince=-1;waypoint=null;return null;}
        if(missingSince<0)missingSince=now;
        if(waypoint!=null){
            if(m.distanceToSqr(waypoint)>2 && level.isLoaded(BlockPos.containing(waypoint)))return waypoint;
            waypoint=null;
        }
        if(now-missingSince<120 || now<attemptAt || !owner.migrationBudget.admit(level.getServer().overworld().getGameTime()))return null;
        attemptAt=now+80;
        waypoint=choose(level,m,b.species);
        if(waypoint!=null && origin==null){
            origin=m.position();
            starts++;
            until=now+400;
        }
        return waypoint;
    }
    private void progress(Mob m){
        double dx=origin.x-m.getX(),dz=origin.z-m.getZ();
        steps=Math.max(steps,(int)Math.sqrt(dx*dx+dz*dz));
    }
    void ate(Mob mob){
        if(origin==null)return;
        progress(mob);
        double dx=origin.x-mob.getX(),dz=origin.z-mob.getZ();
        if(dx*dx+dz*dz>=36 && mob.tickCount<until)success++;
        cancel();
    }
    String info(){
        return " migration_starts="+starts+" migration_success="+success+" migration_steps="+steps+" migration_probes="+probes;
    }
}
