package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.*;
import com.llamalad7.mixinextras.sugar.Local;
import nano.Nests;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.behavior.TryLaySpawnOnFluidNearLand;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(TryLaySpawnOnFluidNearLand.class)
abstract class NestFrogLay {
    @WrapOperation(method="lambda$create$2",at=@At(value="INVOKE",
        target="Lnet/minecraft/server/level/ServerLevel;setBlockAndUpdate(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z"))
    private static boolean jepaNest(ServerLevel level,BlockPos pos,BlockState state,Operation<Boolean> original,
                                    @Local(argsOnly=true) LivingEntity parent){
        boolean placed=original.call(level,pos,state);
        if(parent instanceof Mob mob)Nests.placed(mob,pos,state,placed);
        return placed;
    }
}
