package nano;

import com.google.gson.Gson;
import com.mojang.serialization.Codec;
import java.util.*;
import net.fabricmc.fabric.api.attachment.v1.*;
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
    // This history belongs to a single living animal. It never enters WAITING.
    private static final AttachmentType<Places> PLACES=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","places_v1"),
        Codec.STRING.xmap(s->JSON.fromJson(s,Places.class),JSON::toJson));
    static Places places(Mob mob){return ((AttachmentTarget)mob).getAttachedOrElse(PLACES,Places.EMPTY);}
    static void savePlaces(Mob mob,Places places){((AttachmentTarget)mob).setAttached(PLACES,places);}
    private static final AttachmentType<Mind> INDIVIDUAL=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","mind_v1"),CODEC);
    private static final AttachmentType<List<Mind>> WAITING=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","waiting_v1"),CODEC.listOf());
    static void init(){} // register attachment codecs before loading any world
    static final int PER_SPECIES=128;
    private static AttachmentTarget pool(ServerLevel level){
        return (AttachmentTarget)level.getServer().overworld();
    }
    static List<Mind> waiting(ServerLevel level){
        return pool(level).getAttachedOrElse(WAITING,List.of());
    }
    static void save(Mob mob,Mind mind){((AttachmentTarget)mob).setAttached(INDIVIDUAL,mind);}
    static Mind join(Mob mob,Species species,boolean fresh) {
        var level=(ServerLevel)mob.level();
        Mind current=((AttachmentTarget)mob).getAttached(INDIVIDUAL);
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
