package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import java.util.List;
import nano.FlatFloor;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(Entity.class)
abstract class FlatFloorMixin {
    // If another mod replaces the call site entirely, leave its implementation intact.
    @WrapOperation(require=0,method="collide(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/Vec3;",
        at=@At(value="INVOKE",target="Lnet/minecraft/world/entity/Entity;collideBoundingBox(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;Lnet/minecraft/world/level/Level;Ljava/util/List;)Lnet/minecraft/world/phys/Vec3;"))
    private Vec3 jepaStep(Entity entity,Vec3 movement,AABB box,Level level,List<VoxelShape> shapes,Operation<Vec3> original){
        var floor=FlatFloor.forStep(entity,level);
        var fast=floor==null?null:floor.step(entity,movement,box,level,shapes);
        if(fast!=null && !floor.needsCheck())return fast;
        var actual=original.call(entity,movement,box,level,shapes);
        if(fast!=null)floor.compare(entity,fast,actual);
        return actual;
    }
}
