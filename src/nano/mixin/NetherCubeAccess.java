package nano.mixin;

import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

@Mixin(targets="net.minecraft.world.entity.monster.cubemob.AbstractCubeMob$CubeMobMoveControl")
public interface NetherCubeAccess {
    @Invoker("setDirection") void jepaDirection(float yaw,boolean aggressive);
    @Invoker("setWantedMovement") void jepaMovement(double speed);
}
