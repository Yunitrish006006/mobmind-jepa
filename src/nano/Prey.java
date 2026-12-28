package nano;

import com.mojang.serialization.Codec;
import net.fabricmc.fabric.api.attachment.v1.*;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.LivingEntity;

// One finite allowance for a whole victim, shared by all hunters. Saving
// this with the victim prevents healing and reloads from refilling it.
final class Prey {
    static final AttachmentType<Integer> USED=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","prey_v1"),Codec.intRange(0,Needs.MAX));
    static void init(){}
    static int take(LivingEntity prey,int wanted){
        if(!Ecology.ENABLED)return wanted;
        if(prey instanceof net.minecraft.world.entity.Mob mob && Transitions.converted(mob))return 0;
        var target=(AttachmentTarget)prey;
        int used=target.getAttachedOrElse(USED,0);
        int taken=Math.min(Needs.MAX-used,wanted);
        if(taken>0)target.setAttached(USED,used+taken);
        return taken;
    }
}
