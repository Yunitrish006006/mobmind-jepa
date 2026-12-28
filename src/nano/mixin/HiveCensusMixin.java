package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.*;
import nano.Census;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.animal.bee.Bee;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BeehiveBlockEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(BeehiveBlockEntity.class)
abstract class HiveCensusMixin {
    // Both vanilla and managed bees use this path. A full hive never discards the bee.
    @WrapOperation(method="addOccupant",at=@At(value="INVOKE",
        target="Lnet/minecraft/world/entity/animal/bee/Bee;discard()V"))
    private void jepaStore(Bee bee,Operation<Void> original){
        Census.mark(bee,Census.Event.HIVE_IN);
        original.call(bee);
    }

    @WrapOperation(method="releaseOccupant",at=@At(value="INVOKE",
        target="Lnet/minecraft/world/level/Level;addFreshEntity(Lnet/minecraft/world/entity/Entity;)Z"))
    private static boolean jepaRelease(Level level,Entity bee,Operation<Boolean> original){
        Census.mark(bee,Census.Event.HIVE_OUT);
        return original.call(level,bee);
    }
}
