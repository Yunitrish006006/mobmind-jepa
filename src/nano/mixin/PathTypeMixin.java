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
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(PathTypeCache.class)
abstract class PathTypeMixin implements PathMemo.Access {
    @Unique private PathMemo jepaTypes;

    public PathMemo jepaMemo(){
        if(jepaTypes==null)jepaTypes=new PathMemo();
        return jepaTypes;
    }
    public PathMemo jepaActiveMemo(){
        return jepaTypes!=null && jepaTypes.active()?jepaTypes:null;
    }

    @Inject(method="invalidate",at=@At("HEAD"))
    private void jepaInvalidate(BlockPos pos,CallbackInfo ci){
        if(jepaActiveMemo()!=null)jepaTypes.invalidate();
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
