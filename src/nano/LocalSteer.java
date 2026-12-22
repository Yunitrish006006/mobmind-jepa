package nano;

import nano.Goals.Goal;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Mob;

// One short, level sidestep then forward past a single column. Coordinates
// are expressed in the original forward/side axes, independent of MoveControl.
final class LocalSteer {
    private int x,y,z,fx,fz,sx,sz,deadline;
    private Goal goal;
    private float intent,command;
    private boolean forward,restore;
    private int fallbackUntil;
    private double lastX,lastZ;

    boolean needsPath(int now){return now<fallbackUntil;}
    void attemptedPath(){fallbackUntil=0;}
    boolean active(){return goal!=null;}
    void restore(Mob bot){
        if(restore && Math.abs(Math.IEEEremainder(bot.getYRot()-command,360))<.001)bot.setYRot(intent);
        restore=false;
    }
    void stop(Terrain terrain){
        if(active()){goal=null;terrain.aborts++;}
    }

    private boolean abort(Mob bot,Terrain terrain){
        // A stalled route must give vanilla the next collision. Do not
        // suppress independent encounters long after the obstacle is gone.
        if(active())fallbackUntil=bot.tickCount+20;
        stop(terrain);
        return false;
    }
    private boolean clear(Terrain terrain,ServerLevel level){
        if(!terrain.column(level,x-fx,y,z-fz,false) || !terrain.column(level,x,y,z,false)
            || !terrain.column(level,x+fx,y,z+fz,true)
            || !terrain.column(level,x+2*fx,y,z+2*fz,false))return false;
        return lane(terrain,level,-1,2);
    }
    private boolean lane(Terrain terrain,ServerLevel level,int first,int last){
        // Include a second lateral column for the outer edge of the hitbox
        // while residual velocity decays after turning.
        for(int side=1;side<=2;side++)for(int step=first;step<=last;step++)
            if(!terrain.column(level,x+sx*side+fx*step,y,z+sz*side+fz*step,false))return false;
        return true;
    }
    private boolean start(Mob bot,Terrain terrain,ServerLevel level,Goal next,double dx,double dz,double radius){
        if(Math.max(Math.abs(dx),Math.abs(dz))<.94)return false;
        fx=(int)Math.round(dx);fz=(int)Math.round(dz);
        x=bot.getBlockX();y=bot.getBlockY();z=bot.getBlockZ();
        double cx=bot.getX()-x-.5,cz=bot.getZ()-z-.5;
        // A jump decision can precede physical contact by half a block.
        // Check the row behind as well for the trailing edge of the mob.
        if(Math.abs(cx*fz-cz*fx)+radius>.500001
            || cx*fx+cz*fz+radius<0 || cx*fx+cz*fz+radius>.500001)return false;
        sx=fz;sz=-fx;
        if(!clear(terrain,level)){
            sx=-sx;sz=-sz;
            if(!clear(terrain,level))return false;
        }
        forward=false;
        goal=next;
        deadline=bot.tickCount+60;
        terrain.steers++;
        return true;
    }

    boolean tick(Mob bot,Terrain terrain,Goal next,double dx,double dz,double speed){
        var level=(ServerLevel)bot.level();
        var box=bot.getBoundingBox();
        double radius=Math.max(box.getXsize(),box.getZsize())/2;
        if(!bot.onGround() || radius>.5 || box.getYsize()>2 || box.minY!=bot.getBlockY()
            || bot.getDeltaMovement().horizontalDistanceSqr()>.09)return abort(bot,terrain);
        if(!active()){
            if(!start(bot,terrain,level,next,dx,dz,radius))return false;
        }else if(goal!=next || bot.tickCount>=deadline || bot.getBlockY()!=y
            || Math.abs(bot.getX()-lastX)>.5 || Math.abs(bot.getZ()-lastZ)>.5
            || (!forward && !clear(terrain,level)))return abort(bot,terrain);
        double cx=bot.getX()-x-.5,cz=bot.getZ()-z-.5;
        double ahead=cx*fx+cz*fz,side=cx*sx+cz*sz;
        if(ahead>=1.5+radius){
            goal=null;terrain.completed++;return false;
        }
        if(side>=.5+radius+.01)forward=true;
        if(ahead<radius-1.500001 || side<radius-.500001 || side+radius>2.2
            || (forward && side<.5+radius)){
            return abort(bot,terrain);
        }
        if(forward){
            // Once the entire box has cleared the corner, recheck only
            // the remaining lane. Include the exit for the final stride.
            int first=(int)Math.floor(ahead-radius+.5);
            int last=ahead+radius>2 ? 3 : 2;
            if(!lane(terrain,level,first,last))return abort(bot,terrain);
        }
        lastX=bot.getX();lastZ=bot.getZ();
        int mx=forward?fx:sx,mz=forward?fz:sz;
        intent=bot.getYRot();
        command=(float)Math.toDegrees(Math.atan2(-mx,mz));
        restore=true;
        bot.setYRot(command);
        bot.getMoveControl().setWantedPosition(lastX+mx,y,lastZ+mz,speed);
        return true;
    }
}
