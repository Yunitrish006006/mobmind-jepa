package nano.trace;

import nano.NavigationTrace;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.level.pathfinder.Path;
import org.spongepowered.asm.mixin.*;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.*;

@Mixin(PathNavigation.class)
abstract class PathTraceMixin {
    @Shadow @Final protected Mob mob;
    @Inject(method="moveTo(DDDD)Z",at=@At("HEAD"))
    private void requested(double x,double y,double z,double speed,CallbackInfoReturnable<Boolean> ci){
        var row=NavigationTrace.get(mob);
        if(row!=null)row.begin(mob,x,y,z,speed);
    }
    @Inject(method="createPath(Ljava/util/Set;IZIF)Lnet/minecraft/world/level/pathfinder/Path;",
        at=@At(value="INVOKE",target="Lnet/minecraft/world/level/pathfinder/PathFinder;findPath(Lnet/minecraft/world/level/PathNavigationRegion;Lnet/minecraft/world/entity/Mob;Ljava/util/Set;FIF)Lnet/minecraft/world/level/pathfinder/Path;"))
    private void searching(CallbackInfoReturnable<Path> ci){
        var row=NavigationTrace.get(mob);
        if(row!=null)row.search();
    }
    @Inject(method="moveTo(Lnet/minecraft/world/level/pathfinder/Path;D)Z",at=@At("HEAD"))
    private void issued(Path path,double speed,CallbackInfoReturnable<Boolean> ci){
        var row=NavigationTrace.get(mob);
        if(row!=null)row.issued(mob,path,speed);
    }
    @Inject(method="moveTo(Lnet/minecraft/world/level/pathfinder/Path;D)Z",at=@At("RETURN"))
    private void result(CallbackInfoReturnable<Boolean> ci){
        var row=NavigationTrace.get(mob);
        if(row!=null)row.result(ci.getReturnValue());
    }
    @Inject(method="stop",at=@At("HEAD"),cancellable=true)
    private void stopped(CallbackInfo ci){
        var row=NavigationTrace.get(mob);
        if(row!=null && row.stop(mob))ci.cancel();
    }
    @Inject(method="tick",at=@At("RETURN"))
    private void completed(CallbackInfo ci){
        var row=NavigationTrace.get(mob);
        if(row!=null && mob.getNavigation().isDone())row.finished(mob);
    }
}
