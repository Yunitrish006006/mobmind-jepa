package nano.mixin;

import java.util.stream.Stream;
import nano.Managed;
import nano.SpatialCache;
import net.minecraft.world.level.entity.LevelEntityGetter;
import org.spongepowered.asm.mixin.Shadow;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

// Chunk reloads and dimension transfers use different methods.
@Mixin(ServerLevel.class)
abstract class NewEntityMixin implements SpatialCache.World {
    @Shadow protected abstract LevelEntityGetter<Entity> getEntities();
    public LevelEntityGetter<Entity> jepaGetter(){return getEntities();}

    @Inject(method="addFreshEntity",at=@At("HEAD"))
    private void markNew(Entity entity,CallbackInfoReturnable<Boolean> result){Managed.mark(entity);}

    @ModifyVariable(method="addWorldGenChunkEntities",at=@At("HEAD"),argsOnly=true)
    private Stream<Entity> markGenerated(Stream<Entity> entities){return entities.peek(Managed::mark);}
}
