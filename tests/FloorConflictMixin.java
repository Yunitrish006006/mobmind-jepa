package fixture.mixin;

import java.util.List;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

// Test mod only. A virtual barrier changes the result even over ordinary stone.
@Mixin(Entity.class)
abstract class FloorConflictMixin {
    @Inject(method="collideBoundingBox(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;Lnet/minecraft/world/level/Level;Ljava/util/List;)Lnet/minecraft/world/phys/Vec3;",
            at=@At("RETURN"),cancellable=true)
    private static void barrier(Entity entity,Vec3 movement,AABB box,Level level,
            List<VoxelShape> shapes,CallbackInfoReturnable<Vec3> callback){
        if(entity!=null && entity.getType()==EntityTypes.COW && entity.onGround() && movement.y<0)
            callback.setReturnValue(new Vec3(0,0,0));
    }
}
