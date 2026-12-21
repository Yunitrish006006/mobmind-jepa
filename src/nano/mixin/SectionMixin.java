package nano.mixin;

import nano.SpatialCache;
import net.minecraft.util.ClassInstanceMultiMap;
import net.minecraft.world.level.entity.EntityAccess;
import net.minecraft.world.level.entity.EntitySection;
import org.spongepowered.asm.mixin.*;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.*;

@Mixin(EntitySection.class)
abstract class SectionMixin<T extends EntityAccess> implements SpatialCache.Members {
    @Shadow @Final private ClassInstanceMultiMap<T> storage;
    @Unique private long jepaRevision;

    public long jepaRevision(){return jepaRevision;}
    public Iterable<?> jepaMembers(){return storage;}

    @Inject(method="add",at=@At("RETURN"))
    private void jepaAdded(T entity,CallbackInfo ci){jepaRevision++;}

    @Inject(method="remove",at=@At("RETURN"))
    private void jepaRemoved(T entity,CallbackInfoReturnable<Boolean> ci){
        if(ci.getReturnValueZ())jepaRevision++;
    }
}
