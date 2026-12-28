package nano;

import net.minecraft.core.particles.BlockParticleOption;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.entity.EntityEvent;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.gamerules.GameRules;

// Eating credits nutrition immediately. One pending digestion per body, never
// a queue of item payouts. Slimes still require a successfully stripped block.
final class Meal {
    private static final BlockParticleOption SOIL=new BlockParticleOption(ParticleTypes.BLOCK,Blocks.DIRT.defaultBlockState());
    private static int duration(Species species){
        return switch(species){
            case VILLAGER,ZOMBIE,ZOMBIE_VILLAGER,HUSK,FROSTBITE,DROWNED,MAGMA_CUBE -> 0;
            case SLIME -> 200;
            case COW,MOOSHROOM,SHEEP,GOAT,CAMEL,LLAMA,HORSE,DONKEY,MULE -> 600;
            default -> species.flies()?160:species.water()?240:400;
        };
    }

    static void begin(Brain b){
        if(b.digestAt!=0)return;
        int ticks=duration(b.species);
        if(ticks==0)return;
        b.digestAt=b.bot.level().getGameTime()+ticks;
        Lineages.digestAt(b.bot,b.digestAt);
    }

    static void paid(Brain b){
        var mob=b.bot;
        if(b.species!=Species.SLIME)begin(b);
        if(mob.tickCount<b.chewAt)return;
        b.chewAt=mob.tickCount+20;
        b.chews++;
        var level=(ServerLevel)mob.level();
        if(level.players().isEmpty())return;
        if(b.species==Species.SHEEP)level.broadcastEntityEvent(mob,EntityEvent.EAT_GRASS);
        if(b.species!=Species.FROG)mob.playSound(switch(b.species){
            case FOX -> SoundEvents.FOX_EAT;
            case GOAT -> SoundEvents.GOAT_EAT;
            case HORSE -> SoundEvents.HORSE_EAT;
            case LLAMA -> SoundEvents.LLAMA_EAT;
            case DONKEY -> SoundEvents.DONKEY_EAT;
            case MULE -> SoundEvents.MULE_EAT;
            case MOOSHROOM -> SoundEvents.MOOSHROOM_EAT;
            case DOLPHIN -> SoundEvents.DOLPHIN_EAT;
            case NAUTILUS -> SoundEvents.NAUTILUS_EAT;
            case CAMEL -> SoundEvents.CAMEL_EAT;
            case SNIFFER -> SoundEvents.SNIFFER_EAT;
            case PARROT -> SoundEvents.PARROT_EAT;
            case PANDA -> SoundEvents.PANDA_EAT;
            case SLIME -> SoundEvents.SLIME_SQUISH;
            case ARMADILLO -> SoundEvents.ARMADILLO_EAT;
            case STRIDER -> SoundEvents.STRIDER_EAT;
            default -> SoundEvents.GENERIC_EAT.value();
        },.4f,mob.isBaby()?1.25f:1f);
        var pos=mob.getEyePosition().add(mob.getLookAngle().scale(mob.getBbWidth()*.55));
        level.sendParticles(mob.isInWater()?ParticleTypes.BUBBLE:
            b.species==Species.SLIME?ParticleTypes.ITEM_SLIME:ParticleTypes.COMPOSTER,
            pos.x,pos.y-.1,pos.z,3,.07,.06,.07,.015);
    }

    static void finish(Brain b,ServerLevel level){
        var mob=b.bot;
        if(level.getGameTime()<b.digestAt || b.urgent() || mob.isSleeping() || mob.isPassenger()
            || mob.isVehicle() || !b.species.feedingHabitat(mob))return;
        b.digestAt=0;
        Lineages.digestAt(mob,0);
        b.digested++;
        if(b.species==Species.SLIME){
            if(level.getGameRules().get(GameRules.MOB_DROPS))mob.spawnAtLocation(level,Items.SLIME_BALL);
            level.sendParticles(ParticleTypes.ITEM_SLIME,mob.getX(),mob.getY()+.15,mob.getZ(),8,.2,.08,.2,.05);
            mob.playSound(SoundEvents.SLIME_SQUISH,.7f,.65f);
        }else if(!level.players().isEmpty()){
            // Visual waste only. Nothing to collect, re-eat or leave on the ground.
            boolean wet=mob.isInWater();
            var pos=mob.position().subtract(mob.getLookAngle().multiply(1,0,1).scale(mob.getBbWidth()*.55));
            level.sendParticles(wet?ParticleTypes.BUBBLE:SOIL,pos.x,pos.y+.14,pos.z,5,.08,.05,.08,.025);
            mob.playSound(wet?SoundEvents.BUBBLE_COLUMN_BUBBLE_POP:SoundEvents.COMPOSTER_FILL,.35f,.7f);
        }
    }
}
