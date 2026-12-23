package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import java.util.List;
import java.util.Optional;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.InsideBlockEffectApplier;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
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
    @Unique private boolean jepaFlat;
    @Inject(method="move",at={@At("HEAD"),@At("RETURN")},require=0)
    private void jepaClearStep(CallbackInfo ci){jepaFlat=false;}

    // If another mod replaces the call site entirely, leave its implementation intact.
    @WrapOperation(require=0,method="collide(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/Vec3;",
        at=@At(value="INVOKE",target="Lnet/minecraft/world/entity/Entity;collideBoundingBox(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;Lnet/minecraft/world/level/Level;Ljava/util/List;)Lnet/minecraft/world/phys/Vec3;"))
    private Vec3 jepaStep(Entity entity,Vec3 movement,AABB box,Level level,List<VoxelShape> shapes,Operation<Vec3> original){
        var floor=FlatFloor.forStep(entity,level);
        var fast=floor==null?null:floor.step(entity,movement,box,level,shapes);
        jepaFlat=fast!=null && floor.supportEnabled()
            && Math.floor(entity.getX()+fast.x)==entity.getBlockX()
            && Math.floor(entity.getZ()+fast.z)==entity.getBlockZ();
        if(fast!=null && !floor.needsCheck())return fast;
        var actual=original.call(entity,movement,box,level,shapes);
        if(fast!=null)floor.compare(entity,fast,actual);
        return actual;
    }

    @WrapOperation(require=0,method="checkSupportingBlock",at=@At(value="INVOKE",ordinal=0,
        target="Lnet/minecraft/world/level/Level;findSupportingBlock(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;)Ljava/util/Optional;"))
    private Optional<BlockPos> jepaSupport(Level level,Entity e,AABB box,Operation<Optional<BlockPos>> original){
        if(!jepaFlat)return original.call(level,e,box);
        jepaFlat=false;
        var floor=FlatFloor.forStep(e,level);
        var predicted=floor==null?null:floor.support(e,box);
        if(predicted==null)return original.call(level,e,box);
        if(!floor.checkSupport())return Optional.of(predicted);
        var actual=original.call(level,e,box);
        if(!predicted.equals(actual.orElse(null)))floor.reject(e,"support "+predicted+" vs "+actual);
        return actual;
    }

    @WrapOperation(require=0,method="applyEffectsFromBlocks(Ljava/util/List;Z)V",at=@At(value="INVOKE",
        target="Lnet/minecraft/world/entity/Entity;checkInsideBlocks(Ljava/util/List;Lnet/minecraft/world/entity/InsideBlockEffectApplier$StepBasedCollector;)V"))
    private void jepaContacts(Entity e,List<?> moves,InsideBlockEffectApplier.StepBasedCollector collector,Operation<Void> original){
        var floor=FlatFloor.forStep(e,e.level());
        if(floor==null || !floor.skipAir(e,moves))original.call(e,moves,collector);
    }
}
