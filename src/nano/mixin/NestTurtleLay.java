package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.*;
import nano.Nests;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.animal.turtle.Turtle;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import org.spongepowered.asm.mixin.*;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(targets="net.minecraft.world.entity.animal.turtle.Turtle$TurtleLayEggGoal")
abstract class NestTurtleLay {
    @Shadow @Final private Turtle turtle;
    @WrapOperation(method="tick",at=@At(value="INVOKE",
        target="Lnet/minecraft/world/level/Level;setBlockAndUpdate(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z"))
    private boolean jepaNest(Level level,BlockPos pos,BlockState state,Operation<Boolean> original){
        boolean placed=original.call(level,pos,state);
        Nests.placed(turtle,pos,state,placed);
        return placed;
    }
}
