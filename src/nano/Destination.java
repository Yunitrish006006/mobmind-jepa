package nano;

import nano.Goals.Goal;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.phys.Vec3;

// Owned by one walking brain. Only the server thread can start or end a route.
// The goal auction still runs at its normal cadence, independent of path reuse.
final class Destination {
    enum State { ACTIVE, ARRIVED, INTERRUPTED, STALLED }
    final Goal owner;
    final Vec3 point;
    State state=State.ACTIVE;
    int attempts,rejected,partial;
    private int nextSearch,progressAt;
    private double best=Double.POSITIVE_INFINITY;

    Destination(Goal owner,Vec3 point,int now){
        this.owner=owner;
        this.point=point;
        progressAt=now;
    }
    boolean active(){return state==State.ACTIVE;}
    boolean matches(Goal goal,Vec3 target){return owner==goal && point.equals(target);}
    void finish(Mob mob,State result){
        if(!active())return;
        state=result;
        mob.getNavigation().stop();
        mob.setZza(0);mob.setXxa(0);mob.setJumping(false);
    }
    // Check before a fresh decision can replace the owner, including on a
    // deferred decision tick. A partial path ending is never proof of arrival.
    boolean check(Mob mob){
        double d=mob.distanceToSqr(point);
        if(d<=1)finish(mob,State.ARRIVED);
        else if(d+.25<best){best=d;progressAt=mob.tickCount;}
        else if(mob.tickCount-progressAt>=160)finish(mob,State.STALLED);
        return !active();
    }
    void tick(Mob mob,Terrain stats,double pace){
        var nav=mob.getNavigation();
        if(nav.isDone() && mob.tickCount>=nextSearch && (mob.onGround() || mob.isInWater())){
            nextSearch=mob.tickCount+20;
            attempts++;
            stats.paths++;
            if(!nav.moveTo(point.x,point.y,point.z,0,pace))rejected++;
            else if(nav.getPath()!=null && !nav.getPath().canReach())partial++;
        }
        if(!nav.isDone())nav.tick();
        if(mob.isInWater())mob.getJumpControl().jump();
        mob.getMoveControl().tick();
        mob.getJumpControl().tick();
        mob.getLookControl().tick();
    }
}
