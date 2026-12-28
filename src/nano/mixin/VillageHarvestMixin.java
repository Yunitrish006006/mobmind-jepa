package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import nano.VillageLife;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.ai.behavior.HarvestFarmland;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(HarvestFarmland.class)
abstract class VillageHarvestMixin {
    // Another animal can eat after the farmer chose the crop. Recheck the
    // shared balance immediately before vanilla would break it and emit drops.
    @WrapOperation(method="tick",at=@At(value="INVOKE",target=
        "Lnet/minecraft/server/level/ServerLevel;destroyBlock(Lnet/minecraft/core/BlockPos;ZLnet/minecraft/world/entity/Entity;)Z"))
    private boolean jepaHarvest(ServerLevel level,BlockPos pos,boolean drops,Entity farmer,Operation<Boolean> original){
        return (!(farmer instanceof net.minecraft.world.entity.LivingEntity living) || !nano.Nano.managed(living)
            || VillageLife.harvestable(level,pos)) && original.call(level,pos,drops,farmer);
    }
}
