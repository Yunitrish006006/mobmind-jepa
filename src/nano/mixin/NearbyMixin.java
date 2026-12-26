package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.Predicate;
import nano.Nano;
import nano.SpatialCache;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.EntityGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.entity.LevelEntityGetter;
import net.minecraft.world.phys.AABB;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(Level.class)
abstract class NearbyMixin {
    @WrapOperation(require=0,method="getPushableEntities",at=@At(value="INVOKE",
        target="Lnet/minecraft/world/level/Level;getEntities(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;)Ljava/util/List;"))
    private List<Entity> jepaPush(Level level,Entity actor,AABB area,Predicate<? super Entity> filter,
                                  Operation<List<Entity>> original){
        var cache=SpatialCache.begin(level,actor,filter,SpatialCache.Kind.PUSH);
        if(cache==null)return original.call(level,actor,area,filter);
        try{return original.call(level,actor,area,filter);}
        finally{cache.end();}
    }

    @WrapOperation(require=0,method="getEntities(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;)Ljava/util/List;",
        at=@At(value="INVOKE",target="Lnet/minecraft/world/level/entity/LevelEntityGetter;get(Lnet/minecraft/world/phys/AABB;Ljava/util/function/Consumer;)V"))
    private void jepaNearby(LevelEntityGetter<Entity> getter,AABB area,Consumer<Entity> sink,Operation<Void> original,
                            Entity actor,AABB requested,Predicate<? super Entity> filter){
        var cache=Nano.spatialQueries((Level)(Object)this);
        if(cache!=null && cache.matches((Level)(Object)this,actor,filter))cache.nearby(getter,area,sink,original);
        else original.call(getter,area,sink);
    }
}

@Mixin(EntityGetter.class)
interface CollisionQueryMixin {
    @WrapOperation(require=0,method="getEntityCollisions",at=@At(value="INVOKE",
        target="Lnet/minecraft/world/level/EntityGetter;getEntities(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;Ljava/util/function/Predicate;)Ljava/util/List;"))
    private List<Entity> jepaCollision(EntityGetter level,Entity actor,AABB area,Predicate<? super Entity> filter,
                                       Operation<List<Entity>> original){
        var cache=SpatialCache.begin(level,actor,filter,SpatialCache.Kind.COLLISION);
        if(cache==null)return original.call(level,actor,area,filter);
        try{
            var result=original.call(level,actor,area,filter);
            cache.checkCollisionResult(result);
            return result;
        }
        finally{cache.end();}
    }
}
