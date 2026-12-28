package nano;

import com.google.gson.Gson;
import com.mojang.serialization.Codec;
import java.util.*;
import nano.mixin.AquaticJet;
import nano.mixin.AquaticPuff;
import net.fabricmc.fabric.api.attachment.v1.*;
import net.minecraft.core.BlockPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.animal.dolphin.Dolphin;
import net.minecraft.world.entity.animal.fish.Pufferfish;
import net.minecraft.world.entity.animal.nautilus.AbstractNautilus;
import net.minecraft.world.entity.animal.squid.Squid;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.CustomData;
import net.minecraft.world.phys.Vec3;

public final class Aquatic {
    static boolean nativeTask(Mob mob){
        // BreathAirGoal's threshold in 26.4. gotFish belongs to treasure guidance.
        if(mob instanceof Dolphin dolphin)return dolphin.getAirSupply()<140 || dolphin.gotFish();
        if(mob instanceof AbstractNautilus shell)return shell.isDashing();
        if(mob instanceof Pufferfish fish){
            // Give the vanilla puff goal its first tick even during a meal.
            var level=(ServerLevel)mob.level();
            return fish.getPuffState()!=0 || !level.getEntitiesOfClass(LivingEntity.class,
                fish.getBoundingBox().inflate(2),e->AquaticPuff.jepaThreat().test(level,fish,e)).isEmpty();
        }
        return false;
    }

    // Keep the forecast direction when possible, shortening at the shoreline.
    // No path through an air gap, even if the endpoint is in a second pool.
    static Vec3 wetEscape(Mob mob,Vec3 point){
        if(!mob.isInWater())return point;
        Vec3 here=mob.position(),heading=point.subtract(here).normalize();
        for(int turn=0;turn<5;turn++){
            int steps=(turn+1)/2;
            Vec3 step=heading.yRot((turn%2==0?1:-1)*steps*(float)Math.PI/4).scale(.5);
            Vec3 last=here;
            for(int i=1;i<=10;i++){
                Vec3 next=last.add(step);
                BlockPos pos=BlockPos.containing(next);
                if(!mob.level().isLoaded(pos) || !mob.level().getFluidState(pos).is(FluidTags.WATER))break;
                last=next;
            }
            if(here.distanceToSqr(last)>=1)return last;
        }
        return here;
    }

    // Squid.aiStep uses a jet vector on the tentacle cycle instead of MoveControl.
    static void swim(Mob mob,Vec3 point){
        if(!(mob instanceof Squid squid))return;
        Vec3 delta=point==null?Vec3.ZERO:point.subtract(mob.position());
        Vec3 jet=delta.lengthSqr()<.25?Vec3.ZERO:delta.normalize().scale(.2);
        ((AquaticJet)squid).jepaJet(jet);
        if(jet==Vec3.ZERO)squid.setDeltaMovement(Vec3.ZERO);
    }

    // Vanilla retains variant, health, age and name. Keep the living body's data
    // server-side. A copied bucket can redeem its transfer only once, in any dimension.
    private record Stored(String key,Mind mind,Needs body,Nutrition food,Places places,Social social,int used,boolean manual,long mealAt){}
    private static final String KEY="mc_jepa_nano:bucket_v1";
    private static final int LIMIT=4096;
    private static final Gson JSON=new Gson();
    private static final Codec<Stored> CODEC=Codec.STRING.xmap(s->JSON.fromJson(s,Stored.class),JSON::toJson);
    private static final AttachmentType<List<Stored>> BUCKETS=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","buckets_v1"),CODEC.listOf(0,LIMIT));
    static void init(){}

    public static void pickup(Mob mob,ItemStack stack){
        if(!(mob.level() instanceof ServerLevel level) || Species.of(mob)==null)return;
        Mind mind=Lineages.mind(mob);
        if(mind==null && !Ecology.ENABLED)return;
        if(mind==null)mind=Mind.initial(Species.of(mob).id(),mob.getUUID());
        String key=UUID.randomUUID().toString();
        AttachmentTarget world=(AttachmentTarget)level.getServer().overworld();
        var records=new ArrayList<>(world.getAttachedOrElse(BUCKETS,List.of()));
        // Discarded items never report a release. Bound the outstanding records.
        if(records.size()==LIMIT)records.removeFirst();
        records.add(new Stored(key,mind,Lineages.body(mob),Lineages.nutrition(mob),
            Lineages.places(mob),Lineages.social(mob),((AttachmentTarget)mob).getAttachedOrElse(Prey.USED,0),Nano.test(mob),Lineages.digestAt(mob)));
        world.setAttached(BUCKETS,List.copyOf(records));
        CustomData.update(DataComponents.BUCKET_ENTITY_DATA,stack,tag->tag.putString(KEY,key));
        Census.mark(mob,Census.Event.BUCKET_IN);
    }

    public static void release(Mob mob,CompoundTag tag){
        if(!(mob.level() instanceof ServerLevel level) || Species.of(mob)==null)return;
        String key=tag.getStringOr(KEY,"");
        if(!Ecology.ENABLED && key.isEmpty())return;
        String species=Species.of(mob).id();
        AttachmentTarget world=(AttachmentTarget)level.getServer().overworld();
        var pending=world.getAttachedOrElse(BUCKETS,List.of());
        if(!key.isEmpty())for(Stored record:pending){
            if(!key.equals(record.key) || !species.equals(record.mind.species()))continue;
            var next=new ArrayList<>(pending);
            next.remove(record);
            world.setAttached(BUCKETS,List.copyOf(next));
            Census.mark(mob,Census.Event.BUCKET_OUT);
            Lineages.save(mob,record.mind);
            Lineages.saveBody(mob,record.body);
            Lineages.saveNutrition(mob,record.food);
            Lineages.digestAt(mob,record.mealAt);
            Lineages.savePlaces(mob,record.places);
            Lineages.saveSocial(mob,record.social);
            ((AttachmentTarget)mob).setAttached(Prey.USED,record.used);
            if(record.manual)mob.addTag("jepa_nano");
            return;
        }
        // Untagged or stale buckets must never consume the death queue.
        Lineages.save(mob,Mind.initial(species,mob.getUUID()));
        if(!key.isEmpty())((AttachmentTarget)mob).setAttached(Prey.USED,Needs.MAX);
    }
}
