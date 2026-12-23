package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import nano.PathMemo;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.level.pathfinder.PathTypeCache;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(PathTypeCache.class)
abstract class PathTypeMixin implements PathMemo.Access {
    @Unique private PathMemo jepaTypes;

    public PathMemo jepaMemo(){
        if(jepaTypes==null)jepaTypes=new PathMemo();
        return jepaTypes;
    }

    @WrapOperation(method="compute",at=@At(value="INVOKE",target=
        "Lnet/minecraft/world/level/pathfinder/WalkNodeEvaluator;getPathTypeFromState(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/pathfinder/PathType;"))
    private PathType jepaRawType(BlockGetter level,BlockPos pos,Operation<PathType> original){
        if(jepaTypes==null || !jepaTypes.active())return original.call(level,pos);
        var state=level.getBlockState(pos);
        var cached=jepaTypes.lookup(state);
        if(cached!=null){
            if(PathMemo.VERIFY && cached!=original.call(level,pos))
                throw new IllegalStateException("Path type mismatch at "+pos);
            return cached;
        }
        var type=original.call(level,pos);
        jepaTypes.remember(state,type);
        return type;
    }
}
