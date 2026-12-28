package nano;

import com.google.gson.Gson;
import com.mojang.serialization.Codec;
import java.util.ArrayList;
import java.util.List;
import java.util.function.BooleanSupplier;
import nano.mixin.NestTurtle;
import net.fabricmc.fabric.api.attachment.v1.*;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.Unit;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.memory.MemoryModuleType;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.entity.animal.frog.Frog;
import net.minecraft.world.entity.animal.turtle.Turtle;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;

// Vanilla owns pregnancy, home navigation, laying and hatch timing. Only the
// parents travel from the carrier to its actual clutch, then to new bodies.
public final class Nests {
    private record Parents(Mind first,Mind second,boolean vanilla,boolean manual){}
    private record Clutch(long pos,int eggs,Parents parents){
        Clutch remaining(int count){return new Clutch(pos,Math.min(eggs,count),parents);}
    }
    private static final Gson JSON=new Gson();
    private static final AttachmentType<Parents> CARRIER=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","carrier_v1"),
        Codec.STRING.xmap(s->JSON.fromJson(s,Parents.class),JSON::toJson));
    private static final AttachmentType<List<Clutch>> CLUTCHES=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","clutches_v1"),
        Codec.STRING.xmap(s->JSON.fromJson(s,Clutch.class),JSON::toJson).listOf());
    static void init(){}

    static boolean pregnant(Mob bot){
        return bot instanceof Turtle t && t.hasEgg()
            || bot instanceof Frog f && f.getBrain().hasMemoryValue(MemoryModuleType.IS_PREGNANT);
    }
    static boolean lay(ServerLevel level,Brain a,Brain b){
        if(!Ecology.ENABLED || a.bot.level()!=level || b.bot.level()!=level
            || pregnant(a.bot) || pregnant(b.bot))return false;
        if(a.bot instanceof Turtle turtle)((NestTurtle)turtle).jepaSetHasEgg(true);
        else if(a.bot instanceof Frog frog)frog.getBrain().setMemory(MemoryModuleType.IS_PREGNANT,Unit.INSTANCE);
        else return false;
        remember(a,b,false);
        return true;
    }
    public static void vanilla(Animal parent,Animal mate){
        if(!Ecology.ENABLED || Nano.instance==null || !(parent instanceof Turtle || parent instanceof Frog))return;
        Brain a=Nano.instance.brain(parent),b=Nano.instance.brain(mate);
        if(a!=null && b!=null && a.species==b.species)remember(a,b,true);
    }
    static void remember(Brain a,Brain b,boolean vanilla){
        ((AttachmentTarget)a.bot).setAttached(CARRIER,new Parents(a.mind,b.mind,vanilla,Nano.test(a.bot)));
    }

    public static void placed(Mob carrier,BlockPos pos,BlockState state,boolean placed){
        var target=(AttachmentTarget)carrier;
        var parents=target.removeAttached(CARRIER);
        if(parents==null || !placed || !(carrier.level() instanceof ServerLevel level)
            || !level.getBlockState(pos).is(state.getBlock()))return;
        // A single frogspawn block may yield several tadpoles.
        int eggs=state.getValueOrElse(TurtleEggBlock.EGGS,Integer.MAX_VALUE);
        replace(level.getChunkAt(pos),pos,new Clutch(pos.asLong(),eggs,parents));
    }
    private static Clutch get(LevelChunk chunk,BlockPos pos){
        for(var item:((AttachmentTarget)chunk).getAttachedOrElse(CLUTCHES,List.of()))
            if(item.pos==pos.asLong())return item;
        return null;
    }
    private static void replace(LevelChunk chunk,BlockPos pos,Clutch entry){
        var target=(AttachmentTarget)chunk;
        var list=new ArrayList<>(target.getAttachedOrElse(CLUTCHES,List.of()));
        list.removeIf(item->item.pos==pos.asLong());
        if(entry!=null)list.add(entry);
        if(list.isEmpty())target.removeAttached(CLUTCHES);
        else target.setAttached(CLUTCHES,List.copyOf(list));
    }
    public static void changed(LevelChunk chunk,BlockPos pos,BlockState old,BlockState next){
        if(old==null || !(old.is(Blocks.TURTLE_EGG) || old.is(Blocks.FROGSPAWN) || old.is(Blocks.SNIFFER_EGG)))return;
        var clutch=get(chunk,pos);
        if(clutch==null)return;
        if(!next.is(old.getBlock()))replace(chunk,pos,null);
        else if(next.is(Blocks.TURTLE_EGG) && next.getValue(TurtleEggBlock.EGGS)<clutch.eggs)
            replace(chunk,pos,clutch.remaining(next.getValue(TurtleEggBlock.EGGS)));
    }
    // Survival mining removes the whole block before playerDestroy puts the
    // remaining eggs back. A later replacement must never reclaim that family.
    public static boolean mine(ServerLevel level,BlockPos pos,BooleanSupplier destroy){
        var chunk=level.getChunkAt(pos);
        var clutch=get(chunk,pos);
        boolean broken=destroy.getAsBoolean();
        if(broken && clutch!=null && level.getBlockState(pos).is(Blocks.TURTLE_EGG))
            replace(chunk,pos,clutch.remaining(level.getBlockState(pos).getValue(TurtleEggBlock.EGGS)));
        return broken;
    }

    // Both vanilla blocks remove themselves before addFreshEntity. Retain a
    // snapshot only on that call stack, including across spawnTadpoles().
    private static final class Hatch {
        final Clutch clutch;
        int used;
        Hatch(Clutch clutch){this.clutch=clutch;}
    }
    private static final ScopedValue<Hatch> HATCH=ScopedValue.newInstance();
    public static void hatch(ServerLevel level,BlockPos pos,Runnable action){
        var clutch=get(level.getChunkAt(pos),pos);
        ScopedValue.where(HATCH,new Hatch(clutch)).run(action);
    }
    public static boolean add(Mob young,BooleanSupplier spawn){
        var hatch=HATCH.get();
        var clutch=hatch.clutch;
        if(clutch==null || hatch.used++>=clutch.eggs){
            // Player-added eggs have no recorded parents and cannot draw a rebirth.
            if(Ecology.ENABLED && Species.of(young)!=null)
                Lineages.save(young,Mind.initial(Species.of(young).id(),young.getUUID()));
            return spawn.getAsBoolean();
        }
        Census.mark(young,Census.Event.BIRTH);
        var family=clutch.parents;
        var child=Mind.offspring(family.first,family.second,young.getUUID());
        Lineages.save(young,child.asSpecies(Species.of(young).id()));
        if(family.manual){young.addTag("jepa_nano");young.setSilent(true);young.setPersistenceRequired();}
        boolean accepted=spawn.getAsBoolean();
        if(accepted && Ecology.ENABLED && Nano.instance!=null){
            if(family.vanilla)Nano.instance.ecology.nativeBirths++;
            else Nano.instance.ecology.births++;
        }
        return accepted;
    }
}
