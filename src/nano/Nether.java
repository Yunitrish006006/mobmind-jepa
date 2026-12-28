package nano;

import com.mojang.serialization.Codec;
import java.util.ArrayList;
import nano.mixin.NetherCubeAccess;
import net.fabricmc.fabric.api.attachment.v1.*;
import net.fabricmc.fabric.api.entity.event.v1.ServerLivingEntityEvents;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.memory.MemoryModuleType;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.monster.Strider;
import net.minecraft.world.entity.monster.cubemob.MagmaCube;
import net.minecraft.world.entity.monster.hoglin.Hoglin;
import net.minecraft.world.entity.monster.piglin.Piglin;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.phys.Vec3;

public final class Nether {
    private Nether(){}

    // Vanilla advances conversion and admiration timers inside customServerAiStep.
    // Cold striders need their native return-to-lava goal. Riders already own the
    // whole tick through Fauna's vehicle check.
    static boolean nativeTask(Mob mob){
        if(mob instanceof Piglin pig)return pig.isConverting()
            || pig.getBrain().hasMemoryValue(MemoryModuleType.ADMIRING_ITEM)
            || pig.getOffhandItem().is(Items.GOLD_INGOT);
        if(mob instanceof Strider strider)return strider.isSuffocating() || strider.isInWater();
        if(!(mob instanceof Hoglin hog))return false;
        if(hog.isConverting() || hog.getBrain().hasMemoryValue(MemoryModuleType.NEAREST_REPELLENT)
            || hog.getBrain().hasMemoryValue(MemoryModuleType.AVOID_TARGET))return true;
        // The native sensor sleeps on borrowed ticks. Refresh its input even
        // during long meals, then let vanilla own the actual retreat.
        if(hog.tickCount>1 && hog.tickCount%20!=0)return false;
        var level=(ServerLevel)hog.level();
        var center=hog.blockPosition();
        var scan=level.findBlocksInBoxByManhattanDistance(center,8,4);
        // A 17x17 box touches at most four chunks. Only pay for a per-position
        // filter at a loaded edge, where the block scanner could load terrain.
        if(!level.isLoaded(center.offset(-8,0,-8)) || !level.isLoaded(center.offset(8,0,-8))
            || !level.isLoaded(center.offset(-8,0,8)) || !level.isLoaded(center.offset(8,0,8)))
            scan.filterPos(level::isLoaded);
        var repellent=scan.filterState(state->state.is(BlockTags.HOGLIN_REPELLENTS)).findFirst();
        repellent.ifPresent(pos->hog.getBrain().setMemory(MemoryModuleType.NEAREST_REPELLENT,pos));
        return repellent.isPresent();
    }

    static BlockPos heat(Mob mob){
        if(mob.isInLava())return null;
        var level=mob.level();
        for(var pos:BlockPos.withinManhattan(mob.blockPosition(),5)){
            if(!level.isLoaded(pos))continue;
            var state=level.getBlockState(pos);
            if(!state.is(Blocks.MAGMA_BLOCK) && !state.is(Blocks.LAVA))continue;
            if(pos.closerToCenterThan(mob.position(),1.5))return null;
            // Aim at the exposed surface. A ray to a floor block's center
            // would hit solid ground one block before the heat source.
            if(level.getBlockState(pos.above()).isAir()
                && Harvest.visible(mob,Vec3.atCenterOf(pos).add(0,.501,0),pos))return pos.immutable();
        }
        return null;
    }

    // Cube move controls take a yaw and a hop request, ignoring the usual XYZ.
    static void steer(Mob mob,Vec3 point){
        if(point!=null && mob instanceof MagmaCube
            && mob.getMoveControl() instanceof NetherCubeAccess control){
            control.jepaDirection((float)Math.toDegrees(Math.atan2(mob.getX()-point.x,point.z-mob.getZ())),false);
            control.jepaMovement(1);
        }
    }

    public static boolean meal(Piglin pig,ItemStack stack){
        return Nano.managed(pig) && Species.PIGLIN.eats(stack);
    }

    // The last bite is credited by Nano's AFTER_DEATH handler, after vanilla
    // has already emitted the loot. Keep just this death's edible entities until
    // then. The persistent mark lives on the drop, leaving player stacks intact.
    private static final AttachmentType<ArrayList<ItemEntity>> DROPS=AttachmentRegistry.create(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","prey_drops"));
    private static final AttachmentType<Boolean> SPENT=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","spent_drop_v1"),Codec.BOOL);

    public static void loot(LivingEntity victim,ItemEntity item){
        if(!Ecology.ENABLED || item==null || !victim.isDeadOrDying())return;
        var stack=item.getItem();
        if(Species.PIGLIN.eats(stack) || Species.DOLPHIN.eats(stack))
            ((AttachmentTarget)victim).getAttachedOrCreate(DROPS,ArrayList::new).add(item);
    }
    static void init(){
        if(Ecology.ENABLED)ServerLivingEntityEvents.AFTER_DEATH.register((victim,source)->{
            var body=(AttachmentTarget)victim;
            var items=body.removeAttached(DROPS);
            if(items!=null && body.getAttachedOrElse(Prey.USED,0)>0)
                for(var item:items)((AttachmentTarget)item).setAttached(SPENT,true);
        });
    }
    public static boolean spent(ItemEntity item){
        return Ecology.ENABLED && ((AttachmentTarget)item).getAttachedOrElse(SPENT,false);
    }
}
