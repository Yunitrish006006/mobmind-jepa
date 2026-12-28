package nano.mixin;

import java.util.stream.Stream;
import nano.Census;
import nano.Managed;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.*;

// Chunk reloads and dimension transfers use different methods.
@Mixin(ServerLevel.class)
abstract class NewEntityMixin {
    @Inject(method="addFreshEntity",at=@At("HEAD"))
    private void markNew(Entity entity,CallbackInfoReturnable<Boolean> result){Managed.mark(entity);}

    @ModifyVariable(method="addWorldGenChunkEntities",at=@At("HEAD"),argsOnly=true)
    private Stream<Entity> markGenerated(Stream<Entity> entities){
        return entities.peek(entity->{
            Managed.mark(entity);
            Census.mark(entity,Census.Event.NATURAL);
        });
    }

    @Inject(method="addDuringTeleport",at=@At("HEAD"))
    private void jepaDimension(Entity entity,CallbackInfo ci){Census.mark(entity,Census.Event.DIMENSION_IN);}
}
