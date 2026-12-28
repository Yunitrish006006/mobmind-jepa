package nano;

import net.fabricmc.fabric.api.attachment.v1.AttachmentTarget;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.monster.cubemob.AbstractCubeMob;

// Server-thread conversion callbacks. A replacement must be seeded before ENTITY_LOAD,
// even if the source was outside the set of species controlled in HYBRID mode.
public final class Transitions {
    public interface Split {
        int jepaTakeRemaining();
    }

    // In 26.4 a successful infection discards the villager during killedEntity,
    // before Fabric emits AFTER_DEATH. A failed infection is an ordinary death.
    static boolean converted(Mob mob){
        return Ecology.ENABLED && mob.getRemovalReason()==Entity.RemovalReason.DISCARDED;
    }
    static boolean splits(Mob mob){
        return Ecology.ENABLED && (mob.getType()==EntityTypes.SLIME || mob.getType()==EntityTypes.MAGMA_CUBE)
            && ((AbstractCubeMob)mob).getSize()>1;
    }

    static void convert(Mob from,Mob to,ConversionParams params){
        Mind mind=Lineages.mind(from);
        if(params.type()==ConversionType.SINGLE){
            Census.mark(from,Census.Event.CONVERSION_OUT);
            Census.mark(to,Census.Event.CONVERSION_IN);
            if(mind==null && Species.of(to)==null)return;
            String species=EntityType.getKey(to.getType()).getPath();
            Lineages.save(to,mind==null?Mind.initial(species,from.getUUID()):mind.asSpecies(species));
            Lineages.transferBody(from,to);
        }else if(params.type()==ConversionType.SPLIT_ON_DEATH && splits(from)){
            Census.mark(to,Census.Event.SPLIT);
            if(mind==null)mind=Mind.initial(Species.of(from).id(),from.getUUID());
            Lineages.save(to,mind.split(to.getUUID()));
            Lineages.saveBody(to,Lineages.body(from));
            Nutrition balance=Lineages.nutrition(from);
            int remaining=((Split)from).jepaTakeRemaining();
            int reserve=share(balance.reserve(),remaining);
            Lineages.saveNutrition(from,new Nutrition(balance.reserve()-reserve,balance.readyAt()));
            Lineages.saveNutrition(to,new Nutrition(reserve,balance.readyAt()));

            // Predators can claim only the unspent allowance of the original prey.
            var parent=(AttachmentTarget)from;
            int spent=parent.getAttachedOrElse(Prey.USED,0);
            int allowance=share(Needs.MAX-spent,remaining);
            parent.setAttached(Prey.USED,spent+allowance);
            ((AttachmentTarget)to).setAttached(Prey.USED,Needs.MAX-allowance);
        }
    }

    // Charge each child against the remaining balance. The last takes the remainder.
    static int share(int balance,int remaining){
        return remaining>0?balance/remaining:0;
    }
}
