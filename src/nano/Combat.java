package nano;

import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.animal.polarbear.PolarBear;
import net.minecraft.world.entity.animal.wolf.Wolf;
import net.minecraft.world.entity.EntityType;
import nano.Goals.Goal;

// Allocated only for attackers. Retain numbers and registry names, never a
// reference to a dead victim or a world after doHurtTarget returns.
final class Combat {
    private LivingEntity striking;
    private float initial;
    private int pendingId=-1,pendingTick;
    private String intent;
    private int lastTick=-1, interval=-1, kills;
    private String prey="none", purpose="none";
    private float before=-1, after=-1;

    boolean strike(ServerLevel level,Mob attacker,LivingEntity victim){
        striking=victim;
        initial=victim.getHealth();
        try{return attacker.doHurtTarget(level,victim);}
        finally{striking=null;}
    }

    // Only an explicitly selected hunt or vanilla targeting an edible victim
    // may feed. Retaliation and protection take precedence over the food table.
    private String classify(Brain b,LivingEntity victim){
        Mob mob=b.bot;
        if(b.goal==Goal.DEFEND || mob instanceof Wolf wolf && wolf.isTame())return "defend";
        if(mob instanceof PolarBear && victim instanceof net.minecraft.world.entity.player.Player)return "guard";
        if(mob.getLastHurtByMob()==victim && mob.tickCount-mob.getLastHurtByMobTimestamp()<=100)return "retaliate";
        boolean edible=b.fauna==null?b.species.hunts(victim.getType()):b.fauna.prey(victim);
        // A wild cat can land the killing blow between ecology decisions.
        // Native piglin aggression, in contrast, also covers herd defence.
        if(edible && (victim==striking || mob.getTarget()==victim && b.species!=Species.PIGLIN))return "hunt";
        return "combat";
    }

    // Vanilla clears the target on a lethal hit. Capture its purpose while
    // the target is alive, without crediting blocked or cancelled damage.
    void preview(Brain b,LivingEntity victim){
        pendingId=victim.getId();
        pendingTick=b.bot.tickCount;
        intent=classify(b,victim);
        initial=victim.getHealth();
    }

    boolean impact(Brain b,LivingEntity victim){
        int now=b.bot.tickCount;
        interval=lastTick<0?-1:now-lastTick;
        lastTick=now;
        prey=EntityType.getKey(victim.getType()).getPath();
        boolean matched=pendingId==victim.getId() && pendingTick==now;
        purpose=matched?intent:classify(b,victim);
        before=matched || victim==striking?initial:-1;
        pendingId=-1;
        after=victim.getHealth();
        if(victim.isDeadOrDying())kills++;
        return purpose.equals("hunt");
    }

    String info(){
        return " hit_role="+purpose+" hit_target="+prey+" hit_interval="+interval+" hit_hp_before="+before
            +" hit_hp_after="+after+" kills="+kills;
    }
}
