package nano;

import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.*;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.state.*;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.chunk.*;
import net.minecraft.world.phys.*;
import net.minecraft.world.phys.shapes.*;
import org.spongepowered.asm.mixin.transformer.meta.MixinMerged;
import java.lang.annotation.AnnotationFormatError;
import java.util.HashSet;

// Run once per server. Inspect applied mixins, including plugin-selected ones,
// not just declared JSON entries. Class literals ensure lazy targets are loaded.
record FloorCompatibility(String mode,String reason) {
    static FloorCompatibility inspect(){
        try{
            var mods=FabricLoader.getInstance().getAllMods();
            var base=mods.stream().filter(mod->FlatFloor.trustedRoot(
                mod.getContainingMod().orElse(mod).getMetadata().getId())).toList();
            var known=new HashSet<String>();
            boolean found=false;
            for(Class<?> target:new Class<?>[]{Entity.class,CollisionGetter.class,BlockCollisions.class,
                    CollisionContext.class,EntityCollisionContext.class,Shapes.class,VoxelShape.class,
                    AABB.class,WorldBorder.class,Level.class,ServerLevel.class,BlockGetter.class,
                    LevelChunk.class,LevelChunkSection.class,BlockBehaviour.class,
                    BlockBehaviour.BlockStateBase.class,BlockState.class,Block.class,AirBlock.class,
                    GrassBlock.class,SpreadingSnowyBlock.class,SnowyBlock.class,TransparentBlock.class,HalfTransparentBlock.class}){
                for(var method:target.getDeclaredMethods()){
                    var merged=method.getDeclaredAnnotation(MixinMerged.class);
                    if(merged==null)continue;
                    String name=merged.mixin();
                    if(target==Entity.class && name.equals("nano.mixin.FlatFloorMixin"))found=true;
                    if(!known.add(name))continue;
                    String file=name.replace('.','/')+".class";
                    if(base.stream().anyMatch(mod->mod.findPath(file).isPresent()))continue;
                    System.err.println("[JEPA] Flat floor auto disabled by "+name+" on "+target.getName());
                    return new FloorCompatibility("off","mixin:"+name+":"+target.getSimpleName());
                }
            }
            if(!found)return new FloorCompatibility("off","no_hook");
            return base.size()!=mods.size()?new FloorCompatibility("sample","extra_mods"):new FloorCompatibility("on","base");
        }catch(RuntimeException | LinkageError | AnnotationFormatError error){
            System.err.println("[JEPA] Cannot inspect flat floor compatibility: "+error);
            return new FloorCompatibility("off","inspection_failed");
        }
    }
}
