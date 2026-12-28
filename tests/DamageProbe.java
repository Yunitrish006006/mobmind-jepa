package nano;

import java.util.ArrayList;
import java.util.List;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.entity.event.v1.ServerLivingEntityEvents;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.attributes.Attributes;
import static net.minecraft.commands.Commands.literal;

// Disposable lab only. Observe both paths through the same Fabric callbacks.
// Keep events until the frozen census, since sprint consumes the server log.
public final class DamageProbe implements DedicatedServerModInitializer {
    private final List<String> events=new ArrayList<>();

    private static String trial(LivingEntity victim){
        for(String tag:victim.entityTags())if(tag.startsWith("duel_"))return tag;
        return "missing";
    }

    private void record(LivingEntity victim,String event){
        if(victim.entityTags().contains("quarry"))
            events.add("[JEPA] strike="+trial(victim)+" tick="+victim.level().getGameTime()
                +" hp="+victim.getHealth()+" "+event);
    }

    public void onInitializeServer(){
        ServerLivingEntityEvents.ALLOW_DAMAGE.register((victim,source,amount)->{
            if(!victim.entityTags().contains("quarry"))return true;
            if(source.getDirectEntity() instanceof Mob hunter && hunter.entityTags().contains(trial(victim))){
                Brain b=Nano.instance.brain(hunter);
                String driver=b==null?"vanilla":b.skills.driver(b.fauna).id;
                record(victim,"event=before driver="+driver+" goal="+(b==null?"none":b.goal)
                    +" max="+victim.getMaxHealth()+" attack="+hunter.getAttributeValue(Attributes.ATTACK_DAMAGE)
                    +" amount="+amount);
            }else record(victim,"event=unexpected_source");
            return true;
        });
        ServerLivingEntityEvents.AFTER_DAMAGE.register((victim,source,base,taken,blocked)->
            record(victim,"event=survived"));
        ServerLivingEntityEvents.AFTER_DEATH.register((victim,source)->record(victim,"event=died"));

        CommandRegistrationCallback.EVENT.register((d,ctx,env)->{
            d.register(literal("controlhit").executes(c->{
                if(!(c.getSource().getEntity() instanceof Mob hunter) || !hunter.isNoAi()
                    || !hunter.entityTags().contains("control") || Nano.managed(hunter))return 0;
                var level=c.getSource().getLevel();
                var targets=level.getEntitiesOfClass(Mob.class,hunter.getBoundingBox().inflate(6),
                    v->v.isAlive() && v.isNoAi() && v.entityTags().contains("quarry")
                    && v.entityTags().contains(trial(hunter)) && !Nano.managed(v));
                return targets.size()==1 && hunter.doHurtTarget(level,targets.getFirst())?1:0;
            }));
            // Same native attack in three target states, independent of
            // whether a random AI tick got in ahead of the ecology controller.
            d.register(literal("catimpact").executes(c->{
                if(!(c.getSource().getEntity() instanceof Mob cat) || !Nano.managed(cat)
                    || !cat.entityTags().contains("trialcat"))return 0;
                var level=c.getSource().getLevel();
                var prey=level.getEntitiesOfClass(Mob.class,cat.getBoundingBox().inflate(2),
                    v->v.isAlive() && v.entityTags().contains("trialrabbit"));
                if(prey.size()!=1)return 0;
                var rabbit=prey.getFirst();
                if(!cat.entityTags().contains("incidental"))cat.setTarget(rabbit);
                if(cat.entityTags().contains("provoked"))cat.setLastHurtByMob(rabbit);
                return cat.doHurtTarget(level,rabbit)?1:0;
            }));
            d.register(literal("strikereport").executes(c->{
                for(String line:events)c.getSource().sendSuccess(()->Component.literal(line),false);
                events.clear();
                return 1;
            }));
        });
    }
}
