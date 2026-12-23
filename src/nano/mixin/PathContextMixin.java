package nano.mixin;

import nano.PathMemo;
import net.minecraft.world.level.pathfinder.PathfindingContext;
import net.minecraft.world.level.pathfinder.PathTypeCache;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;

@Mixin(PathfindingContext.class)
abstract class PathContextMixin implements PathMemo.Context {
    @Shadow @Final private PathTypeCache cache;

    public PathMemo jepaActiveMemo(){
        return cache==null?null:((PathMemo.Access)cache).jepaActiveMemo();
    }
}
