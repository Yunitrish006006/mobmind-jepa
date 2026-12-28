package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.*;
import nano.Nests;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.level.block.TurtleEggBlock;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(TurtleEggBlock.class)
abstract class NestTurtleHatch {
    @WrapMethod(method="randomTick")
    private void jepaHatch(BlockState state,ServerLevel level,BlockPos pos,RandomSource random,Operation<Void> original){
        Nests.hatch(level,pos,()->original.call(state,level,pos,random));
    }
    @WrapOperation(method="randomTick",at=@At(value="INVOKE",
        target="Lnet/minecraft/server/level/ServerLevel;addFreshEntity(Lnet/minecraft/world/entity/Entity;)Z"))
    private boolean jepaNewborn(ServerLevel level,Entity child,Operation<Boolean> original){
        return Nests.add((Mob)child,()->original.call(level,child));
    }
}
