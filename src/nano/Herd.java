package nano;

import java.util.UUID;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.*;

// Only the current observation holds pointers. This scratch space is emptied
// with Sight after each decision, including when multiple rays hit one cow.
final class Herd {
    enum Mode { OFF, FAMILIAR, ALARM }
    static final Mode MODE=switch(System.getProperty("jepa.social","off")){
        case "familiar" -> Mode.FAMILIAR;
        case "alarm" -> Mode.ALARM;
        default -> Mode.OFF;
    };
    static final class Contacts {
        private final LivingEntity[] cows=new LivingEntity[15];
        private final double[] distances=new double[15];
        private int count;
        void clear(){
            while(count>0)cows[--count]=null;
        }
        void see(LivingEntity other,double distance){
            for(int i=0;i<count;i++)if(cows[i]==other){
                distances[i]=Math.min(distances[i],distance);
                return;
            }
            cows[count]=other;
            distances[count++]=distance;
        }
    }

    private Social memory;
    private Social.Warning published,received;
    private int sender=-1,alerts;
    private long lastAccepted=-1;
    Herd(Mob bot){memory=Lineages.social(bot);}
    int strength(UUID other,long now){return memory.strength(other,now);}
    void reset(){
        published=received=null;
        sender=-1;
        lastAccepted=-1;
    }
    static long clock(ServerLevel level){return level.getServer().overworld().getGameTime();}
    boolean interrupt(boolean hurt,long now){
        return received!=null && (hurt || received.expired(now));
    }
    void observe(Nano nano,Mob bot,Vision.Sight sight,long now,double spacing,Social.Access access){
        // The scheduler immediately rechecks a new FLEE. Retain its original
        // bearing until interrupted or expired, without sampling a hidden peer.
        if(!access.retain(received,now)){
            received=null;
            sender=-1;
        }
        if(sight.priority==4 && MODE==Mode.ALARM && !nano.collecting()){
            float away=(float)Math.toDegrees(Math.atan2(sight.target.getX()-bot.getX(),bot.getZ()-sight.target.getZ()));
            published=new Social.Warning(now,away);
        }
        if(access!=Social.Access.FULL)return;
        Social before=memory;
        var contacts=sight.contacts;
        int best=0;
        for(int i=0;i<contacts.count;i++){
            var cow=contacts.cows[i];
            if(!cow.isAlive() || cow.getUUID().equals(bot.getUUID()))continue;
            double distance=bot.distanceToSqr(cow);
            var id=cow.getUUID();
            int score=before.strength(id,now);
            if(distance<=9){
                var next=memory.encounter(bot.getUUID(),id,now);
                if(next!=memory){
                    nano.socialObservations++;
                    if(score==Social.FAMILIAR-1)nano.socialBonds++;
                    memory=next;
                }
            }
            // A new encounter can influence the next decision only.
            if(score<Social.FAMILIAR)continue;
            double hit=contacts.distances[i];
            if(sight.priority==2 && hit>spacing && (score>best || score==best && hit<sight.distance)){
                sight.target=cow;
                sight.distance=hit;
                best=score;
            }
            if(MODE==Mode.ALARM && distance<=36 && (received==null || received.tick()>lastAccepted)){
                var source=nano.warning(cow);
                if(source!=null && source.audible(now,score,distance,lastAccepted)
                    && (received==null || source.tick()>received.tick())){
                    received=source;
                    sender=cow.getId();
                }
            }
        }
        if(before!=memory)Lineages.saveSocial(bot,memory);
    }
    boolean react(Nano owner,Goals.Goal goal){
        if(received!=null && (goal==Goals.Goal.EXPLORE || goal==Goals.Goal.GROUP)){
            if(received.tick()>lastAccepted){
                lastAccepted=received.tick();
                alerts++;
                owner.socialAlarms++;
            }
            return true;
        }
        received=null;
        sender=-1;
        return false;
    }
    Social.Warning warning(){return published;}
    boolean received(){return received!=null;}
    float escape(){return received.yaw();}
    static String info(Herd herd,long now){
        int count=0,strongest=0;
        if(herd!=null)for(var tie:herd.memory.ties()){
            int score=tie.strength(now);
            if(score>0)count++;
            strongest=Math.max(strongest,score);
        }
        return " social="+MODE.name().toLowerCase(java.util.Locale.ROOT)+" ties="+count+" strength="+strongest
            +" alert_id="+(herd==null?-1:herd.sender)
            +" alerts="+(herd==null?0:herd.alerts);
    }
}
