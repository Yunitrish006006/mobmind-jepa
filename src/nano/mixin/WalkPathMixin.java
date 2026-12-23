package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import nano.PathMemo;
import net.minecraft.world.level.pathfinder.PathfindingContext;
import net.minecraft.world.level.pathfinder.PathType;
import net.minecraft.world.level.pathfinder.WalkNodeEvaluator;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(WalkNodeEvaluator.class)
abstract class WalkPathMixin {
    @WrapOperation(require=0,method="getPathTypeStatic(Lnet/minecraft/world/level/pathfinder/PathfindingContext;Lnet/minecraft/core/BlockPos$MutableBlockPos;)Lnet/minecraft/world/level/pathfinder/PathType;",
        at=@At(value="INVOKE",target="Lnet/minecraft/world/level/pathfinder/WalkNodeEvaluator;checkNeighbourBlocks(Lnet/minecraft/world/level/pathfinder/PathfindingContext;IIILnet/minecraft/world/level/pathfinder/PathType;)Lnet/minecraft/world/level/pathfinder/PathType;"))
    private static PathType jepaNeighbours(PathfindingContext context,int x,int y,int z,PathType base,Operation<PathType> original){
        var view=(PathMemo.Context)context;
        var memo=view.jepaActiveMemo();
        if(memo==null || base!=PathType.WALKABLE || !memo.plainNeighbours(view,x,y,z))
            return original.call(context,x,y,z,base);
        if(PathMemo.VERIFY)memo.verifyNeighbours(base,original.call(context,x,y,z,base));
        return base;
    }
}
