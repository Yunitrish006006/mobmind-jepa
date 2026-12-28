package nano;

import java.util.ArrayList;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.animal.Animal;
import nano.Goals.Goal;

// Server-thread only. A pair owns one shared contact clock and one birth.
final class Ecology {
    static final boolean ENABLED="on".equals(System.getProperty("jepa.ecology"));
    private static final int CONTACT=60, TIMEOUT=240, LOCAL_LIMIT=12;
    private final ArrayList<Pair> pairs=new ArrayList<>();
    long births,nativeBirths,foodUsed;
    private final java.util.Map<String,Long> causes=new java.util.TreeMap<>();
    private String lastDeath="none";
    void death(Brain victim,net.minecraft.world.damagesource.DamageSource source){
        String cause=source.getMsgId();
        causes.merge(cause,1L,Long::sum);
        var attacker=source.getEntity();
        lastDeath=victim.species.id()+"/"+cause+"/"+(attacker==null?"none":
            net.minecraft.world.entity.EntityType.getKey(attacker.getType()).getPath());
    }
    String mortality(){
        var totals=new java.util.StringJoiner(",");
        causes.forEach((cause,count)->totals.add(cause+"="+count));
        return "[JEPA] last_death="+lastDeath+" causes="+(causes.isEmpty()?"none":totals);
    }
    // Only count a vanilla child once the level accepts it. Failed spawns
    // must not keep entity or level references alive.
    final java.util.Set<net.minecraft.world.entity.AgeableMob> nativeYoung=java.util.Collections.newSetFromMap(new java.util.WeakHashMap<>());

    static int stock(CommandSourceStack source,Species kind,int radius){
        var level=source.getLevel();
        var center=BlockPos.containing(source.getPosition());
        int count=0,left=0;
        for(int x=-radius;x<=radius;x++)for(int z=-radius;z<=radius;z++){
            var pos=center.offset(x,0,z);
            if(!level.isLoaded(pos)){
                source.sendFailure(Component.literal("[JEPA] stock area not loaded"));
                return 0;
            }
            if(kind.food(level.getBlockState(pos))){
                count++;
                left+=Pasture.remaining(level,pos,kind);
            }
        }
        String line="[JEPA] stock="+kind.id()+" patches="+count+" remaining="+left+" capacity="+count*Pasture.CAPACITY;
        source.sendSuccess(()->Component.literal(line),false);
        return 1;
    }
    void compete(Nano owner,ServerLevel level,Brain a,Goals goals){
        if(owner.collecting() || goals.score>=70 || !a.canCourt(level.getServer().overworld().getGameTime()))return;
        if(a.pair==null && a.bot.tickCount>=a.nextMateCheck){
            a.nextMateCheck=a.bot.tickCount+20;
            long now=level.getServer().overworld().getGameTime();
            var group=level.getEntitiesOfClass(Animal.class,a.bot.getBoundingBox().inflate(8),
                m->m.getType()==a.bot.getType() && m.isAlive());
            if(group.size()>=LOCAL_LIMIT)return;
            Brain best=null;
            double distance=36;
            for(var mate:group){
                if(mate==a.bot || Nano.test(mate)!=Nano.test(a.bot))continue;
                double d=a.bot.distanceToSqr(mate);
                if(d>distance || d==distance && best!=null && mate.getId()>=best.bot.getId())continue;
                var b=owner.brain(mate);
                if(b==null || b.pair!=null || !b.canCourt(now)
                    || a.mind.related(b.mind)
                    || !a.bot.hasLineOfSight(mate))continue;
                best=b;distance=d;
            }
            if(best!=null)pairs.add(new Pair(a,best,now));
        }
        if(a.pair!=null)goals.offer(Goal.COURT,70);
    }

    // Resolve after both AI ticks. Paused ticks, unloaded entities and
    // interrupted encounters cannot earn elapsed contact time.
    void finish(Nano owner,long now){
        for(int i=pairs.size()-1;i>=0;i--){
            Pair pair=pairs.get(i);
            if(!pair.tick(owner,now)){
                pair.cancel();
                pairs.remove(i);
            }
        }
    }
    static final class Pair {
        private final Brain a,b;
        private final long start;
        private long first=-1,second=-1,checked=-1;
        int contact;
        boolean finalCheck(){return contact==CONTACT-1;}

        Pair(Brain a,Brain b,long now){
            this.a=a;this.b=b;start=now;
            a.pair=b.pair=this;
        }
        void cancel(){
            for(Brain parent:new Brain[]{a,b})if(parent.pair==this){
                parent.pair=null;
                parent.nextMateCheck=parent.bot.tickCount+20;
            }
        }
        void drive(Brain self){
            var mob=self.bot;
            var mate=self==a?b.bot:a.bot;
            long now=((ServerLevel)mob.level()).getServer().overworld().getGameTime();
            if(self==a)first=now;else second=now;
            if(mob.distanceToSqr(mate)>4)
                mob.getMoveControl().setWantedPosition(mate.getX(),mate.getY(),mate.getZ(),.8);
            if(self.fauna!=null && mob.distanceToSqr(mate)>9)self.fauna.hop();
            mob.getMoveControl().tick();
            mob.getJumpControl().tick();
            mob.getLookControl().setLookAt(mate,30,30);
            mob.getLookControl().tick();
        }
        private boolean tick(Nano owner,long now){
            if(a.pair!=this || b.pair!=this || owner.collecting() || now-start>TIMEOUT
                || a.bot.level()!=b.bot.level() || !a.canCourt(now) || !b.canCourt(now))return false;
            if(checked==now)return true;
            if(checked!=now-1)contact=0;
            checked=now;
            if(first!=now || second!=now || a.bot.distanceToSqr(b.bot)>9 || !a.bot.hasLineOfSight(b.bot)){
                contact=0;
                return true;
            }
            if(++contact<CONTACT)return true;
            var level=(ServerLevel)a.bot.level();
            var mother=(Animal)a.bot;
            if(level.getEntitiesOfClass(Animal.class,mother.getBoundingBox().inflate(8),
                m->m.getType()==mother.getType() && m.isAlive()).size()>=LOCAL_LIMIT)return false;
            if(a.species.family==Species.Family.EGGS){
                if(a.species==Species.SNIFFER?Land.lay(level,a,b):Nests.lay(level,a,b)){a.spend(now);b.spend(now);}
                return false;
            }
            var child=mother.getBreedOffspring(level,(Animal)b.bot);
            if(child==null || child.getType()!=mother.getType())return false;
            child.setBaby(true);
            child.snapTo(mother.getX(),mother.getY(),mother.getZ(),0,0);
            if(!level.getWorldBorder().isWithinBounds(child.blockPosition()) || !level.noCollision(child))return false;
            if(Nano.test(mother)){
                child.addTag("jepa_nano");child.setSilent(true);child.setPersistenceRequired();
            }
            Census.mark(child,Census.Event.BIRTH);
            Lineages.inherit(child,a.mind,b.mind);
            if(level.addFreshEntity(child)){
                a.spend(now);b.spend(now);
                owner.ecology.births++;
            }
            return false;
        }
    }
}
