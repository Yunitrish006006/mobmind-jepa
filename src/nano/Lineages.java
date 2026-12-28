package nano;

import com.google.gson.Gson;
import com.mojang.serialization.Codec;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import java.util.*;
import net.fabricmc.fabric.api.attachment.v1.*;
import net.fabricmc.fabric.api.entity.event.v1.ServerLivingEntityEvents;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Mob;

// Fabric saves each living mind with the entity and the pending queue in its world's overworld.
final class Lineages {
    private static final Gson JSON=new Gson();
    private static final Codec<Mind> CODEC=Codec.STRING.xmap(s->JSON.fromJson(s,Mind.class),JSON::toJson);
    // Body state stays on the live entity and never enters the rebirth queue.
    private static final AttachmentType<Needs> BODY=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","body_v1"),Codec.INT.xmap(Needs::unpack,Needs::pack));
    static Needs body(Mob mob){return ((AttachmentTarget)mob).getAttachedOrElse(BODY,Needs.FRESH);}
    static void saveBody(Mob mob,Needs n){((AttachmentTarget)mob).setAttached(BODY,n);}
    private static final Codec<Nutrition> FOOD=RecordCodecBuilder.create(i->i.group(
        Codec.intRange(0,Nutrition.MAX).fieldOf("reserve").forGetter(Nutrition::reserve),
        Codec.LONG.validate(tick->tick>=0?DataResult.success(tick):DataResult.error(()->"Invalid cooldown"))
            .fieldOf("readyAt").forGetter(Nutrition::readyAt)
    ).apply(i,Nutrition::new));
    private static final AttachmentType<Nutrition> NUTRITION=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","nutrition_v1"),FOOD);
    static Nutrition nutrition(Mob mob){return ((AttachmentTarget)mob).getAttachedOrElse(NUTRITION,Nutrition.EMPTY);}
    static void saveNutrition(Mob mob,Nutrition n){((AttachmentTarget)mob).setAttached(NUTRITION,n);}
    // Keep the original key for existing slime saves. Other species use a
    // distinct clock so a conversion cannot create a slimeball payout.
    private static final AttachmentType<Long> DIGEST_AT=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","slime_digest_at_v1"),Codec.LONG);
    private static final AttachmentType<Long> MEAL_AT=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","meal_at_v1"),Codec.LONG);
    private static AttachmentType<Long> clock(Mob mob){
        return mob.getType()==net.minecraft.world.entity.EntityTypes.SLIME?DIGEST_AT:MEAL_AT;
    }
    static long digestAt(Mob mob){return ((AttachmentTarget)mob).getAttachedOrElse(clock(mob),0L);}
    static void digestAt(Mob mob,long tick){
        var target=(AttachmentTarget)mob;
        if(tick>0)target.setAttached(clock(mob),tick);
        else target.removeAttached(clock(mob));
    }
    // This history belongs to a single living animal. It never enters WAITING.
    private static final AttachmentType<Places> PLACES=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","places_v1"),
        Codec.STRING.xmap(s->JSON.fromJson(s,Places.class),JSON::toJson));
    static Places places(Mob mob){return ((AttachmentTarget)mob).getAttachedOrElse(PLACES,Places.EMPTY);}
    static void savePlaces(Mob mob,Places places){((AttachmentTarget)mob).setAttached(PLACES,places);}
    private static final Codec<Social.Tie> TIE=RecordCodecBuilder.create(i->i.group(
        Codec.LONG.fieldOf("most").forGetter((Social.Tie t)->t.id().getMostSignificantBits()),
        Codec.LONG.fieldOf("least").forGetter((Social.Tie t)->t.id().getLeastSignificantBits()),
        Codec.LONG.validate(tick->tick>=0?DataResult.success(tick):DataResult.error(()->"Invalid social tick"))
            .fieldOf("tick").forGetter(Social.Tie::tick),
        Codec.intRange(1,Social.MAX).fieldOf("score").forGetter(Social.Tie::score)
    ).apply(i,(most,least,tick,score)->new Social.Tie(new UUID(most,least),tick,score)));
    private static final AttachmentType<Social> SOCIAL=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","social_v1"),
        TIE.listOf(0,Social.LIMIT).validate(ties->Social.distinct(ties)
            ?DataResult.success(ties):DataResult.error(()->"Duplicate companion")).xmap(Social::new,Social::ties));
    static Social social(Mob mob){return ((AttachmentTarget)mob).getAttachedOrElse(SOCIAL,Social.EMPTY);}
    static void saveSocial(Mob mob,Social social){((AttachmentTarget)mob).setAttached(SOCIAL,social);}
    private static final AttachmentType<Mind> INDIVIDUAL=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","mind_v1"),CODEC);
    private static final AttachmentType<List<Mind>> WAITING=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","waiting_v1"),CODEC.listOf());
    static void init(){
        // Fabric fires this before addFreshEntity, so join sees the assigned identity.
        if(Ecology.ENABLED)ServerLivingEntityEvents.MOB_CONVERSION.register(Transitions::convert);
    }
    static final int PER_SPECIES=128;
    private static AttachmentTarget pool(ServerLevel level){
        return (AttachmentTarget)level.getServer().overworld();
    }
    static List<Mind> waiting(ServerLevel level){
        return pool(level).getAttachedOrElse(WAITING,List.of());
    }
    static void save(Mob mob,Mind mind){((AttachmentTarget)mob).setAttached(INDIVIDUAL,mind);}
    static Mind mind(Mob mob){return ((AttachmentTarget)mob).getAttached(INDIVIDUAL);}
    static boolean hasMind(Mob mob){return mind(mob)!=null;}
    private static <T> void transfer(Mob from,Mob to,AttachmentType<T> type){
        T value=((AttachmentTarget)from).getAttached(type);
        if(value!=null)((AttachmentTarget)to).setAttached(type,value);
    }
    static void transferBody(Mob from,Mob to){
        transfer(from,to,BODY);
        transfer(from,to,NUTRITION);
        transfer(from,to,MEAL_AT);
        transfer(from,to,PLACES);
        transfer(from,to,SOCIAL);
        transfer(from,to,Prey.USED);
    }
    // Seed the newborn before entity load. join() then returns its own mind
    // without looking for a deceased individual in the world's queue.
    static void inherit(Mob child,Mind a,Mind b){
        save(child,Mind.offspring(a,b,child.getUUID()));
    }
    static Mind join(Mob mob,Species species,boolean fresh) {
        var level=(ServerLevel)mob.level();
        Mind current=mind(mob);
        if(current!=null && current.species().equals(species.id()))return current;
        Mind mind=null;
        if(fresh) {
            List<Mind> all=waiting(level);
            for(int i=0;i<all.size();i++){
                if(!all.get(i).species().equals(species.id()))continue;
                List<Mind> next=new ArrayList<>(all);
                mind=next.remove(i).successor(level.getServer().overworld().getGameTime());
                pool(level).setAttached(WAITING,List.copyOf(next));
                break;
            }
        }
        if(mind==null)mind=Mind.initial(species.id(),mob.getUUID());
        save(mob,mind);
        return mind;
    }
    static boolean offer(ServerLevel level,Mind mind,int chance) {
        if(chance==0 || level.getRandom().nextInt(100)>=chance)return false;
        var queue=new ArrayList<>(waiting(level));
        int first=-1, count=0;
        for(int i=0;i<queue.size();i++) {
            Mind item=queue.get(i);
            if(item.lineage().equals(mind.lineage()))return false;
            if(item.species().equals(mind.species())){
                if(first<0)first=i;
                count++;
            }
        }
        if(count>=PER_SPECIES)queue.remove(first);
        queue.add(mind);
        pool(level).setAttached(WAITING,List.copyOf(queue));
        return true;
    }
}
