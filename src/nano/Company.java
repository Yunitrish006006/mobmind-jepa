package nano;

import java.util.ArrayList;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.phys.Vec3;
import nano.Goals.Goal;

// Scratch candidates do not survive a scan. Only a directly observed threat
// can publish a warning. Receivers never obtain the attacker's position.
final class Company {
    static boolean supported(Species s){
        return Ecology.ENABLED && Herd.MODE!=Herd.Mode.OFF && switch(s){
            case SHEEP,PIG,CHICKEN,GOAT,MOOSHROOM,WOLF -> true;
            default -> false;
        };
    }
    private final ArrayList<Entity> buffer=new ArrayList<>(12);
    private Social memory;
    private Social.Warning warning,heard;
    private long last=-1;
    private int next,peer=-1,sender=-1,scans,alerts,moves,meals,pack;
    private Vec3 point;
    private Goal cue;
    private boolean guiding;
    boolean guiding(){return guiding;}
    Company(Mob bot){memory=Lineages.social(bot);}
    private static boolean available(Mob mob){
        return !mob.isBaby() && !mob.isPassenger() && !mob.isVehicle() && !mob.isSleeping()
            && !mob.isInvisible() && mob.isAlive() && !mob.isRemoved() && !mob.isInWater()
            && !(mob instanceof TamableAnimal pet && pet.isTame());
    }
    void reset(){warning=heard=null;sender=peer=-1;point=null;cue=null;}
    private void scan(Nano owner,ServerLevel level,Brain b,long now){
        var mob=b.bot;
        scans++;
        next=mob.tickCount+20;
        point=null;cue=null;peer=-1;
        level.getEntities(mob.getType(),mob.getBoundingBox().inflate(8,3,8),e->e!=mob,buffer,12);
        Social before=memory;
        int best=0;
        double closest=64;
        for(Entity e:buffer){
            if(!(e instanceof Mob other) || !available(other) || Nano.test(other)!=Nano.test(mob))continue;
            var mate=owner.brain(other);
            if(mate==null || mate.company==null)continue;
            double d=mob.distanceToSqr(other);
            if(d>64)continue;
            int score=before.strength(other.getUUID(),now);
            if((score<Social.FAMILIAR && d>9) || !mob.hasLineOfSight(other))continue;
            if(d<=9){
                Social updated=memory.encounter(mob.getUUID(),other.getUUID(),now);
                if(updated!=memory){
                    owner.socialObservations++;
                    if(score==Social.FAMILIAR-1)owner.socialBonds++;
                    memory=updated;
                }
            }
            if(score<Social.FAMILIAR)continue;
            var notice=mate.company.warning;
            if(Herd.MODE==Herd.Mode.ALARM && notice!=null && notice.audible(now,score,d,last)
                && (heard==null || notice.tick()>heard.tick())){
                heard=notice;sender=other.getId();
            }
            boolean hunting=b.species==Species.WOLF && mate.goal==Goal.PURSUE;
            boolean feeding=mate.goal==Goal.EAT && mate.eatTicks>0;
            if(hunting || feeding){
                if(d<=4 || !b.goals.wantsFood(b.needs))continue;
            }else if(d<=16 || other.getId()>mob.getId() || mate.urgent())continue;
            int rank=score+(feeding || hunting?Social.MAX:0);
            if(rank<best || rank==best && d>=closest)continue;
            point=other.position();peer=other.getId();
            cue=hunting?Goal.PURSUE:feeding?Goal.EAT:Goal.GROUP;
            closest=d;best=rank;
        }
        buffer.clear();
        if(before!=memory)Lineages.saveSocial(mob,memory);
    }
    void decide(Nano owner,ServerLevel level,Brain b,Entity danger){
        guiding=false;
        var mob=b.bot;
        if(owner.collecting() || !available(mob) || mob.tickCount<b.panicUntil){
            reset();return;
        }
        long now=Herd.clock(level);
        if(heard!=null && heard.expired(now)){heard=null;sender=-1;}
        if(danger!=null){
            heard=null;sender=-1;
            if(Herd.MODE==Herd.Mode.ALARM){
                float yaw=(float)Math.toDegrees(Math.atan2(danger.getX()-mob.getX(),mob.getZ()-danger.getZ()));
                warning=new Social.Warning(now,yaw);
            }
            return;
        }
        if(mob.tickCount>=next)scan(owner,level,b,now);
        Goals g=b.goals;
        if(heard!=null && (g.best==Goal.EXPLORE || g.best==Goal.GROUP || g.best==Goal.SEARCH)){
            if(last<heard.tick()){
                alerts++;owner.socialAlarms++;last=heard.tick();
            }
            g.offer(Goal.FLEE,150);
            return;
        }
        heard=null;sender=-1;
        if(point==null || mob.distanceToSqr(point)<=4)return;
        if(cue==Goal.GROUP){
            if(g.best!=Goal.EXPLORE || b.needs.fatigue()>=7200)return;
            moves++;
        }else{
            if(g.best!=Goal.SEARCH || !g.wantsFood(b.needs))return;
            if(cue==Goal.PURSUE)pack++;else meals++;
        }
        guiding=true;
        g.offer(Goal.GROUP,80);
    }
    Vec3 point(){return point;}
    int peer(){return peer;}
    Vec3 escape(){return heard==null?null:Vec3.directionFromRotation(0,heard.yaw());}
    String info(long now){
        int high=0;
        for(var tie:memory.ties())high=Math.max(high,tie.strength(now));
        return " company_strength="+high+" company_alerts="+alerts+" company_id="+sender+" company_scans="+scans
            +" company_moves="+moves+" company_meals="+meals+" pack_assists="+pack;
    }
}
