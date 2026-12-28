package probe;

import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.entity.FakePlayer;
import net.minecraft.network.chat.Component;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.animal.fish.AbstractSchoolingFish;
import net.minecraft.world.item.*;
import net.minecraft.world.level.block.entity.DispenserBlockEntity;
import net.minecraft.world.phys.Vec3;
import static net.minecraft.commands.Commands.literal;

// Private stage server only. Exercise the same pickup path as a survival player.
// The actual release is a vanilla dispenser activation after a full restart.
public final class WaterProbe implements DedicatedServerModInitializer {
    public void onInitializeServer(){
        CommandRegistrationCallback.EVENT.register((dispatcher,ctx,env)->dispatcher.register(
            literal("waterprobe").executes(c->{
                var source=c.getSource();
                if(!(source.getEntity() instanceof Mob mob))return 0;
                String line="[JEPA] water="+mob.getId()+" air="+mob.getAirSupply()+" y="+mob.getY()
                    +" wet="+mob.isInWater()+" mounted="+mob.isVehicle()
                    +" follower="+(mob instanceof AbstractSchoolingFish fish && fish.isFollower());
                source.sendSuccess(()->Component.literal(line),false);
                return 1;
            }).then(literal("catch").executes(c->{
                var level=c.getSource().getLevel();
                if(!(c.getSource().getEntity() instanceof Mob mob)
                    || !(level.getBlockEntity(mob.blockPosition().below()) instanceof DispenserBlockEntity box))return 0;
                var player=FakePlayer.get(level);
                var hand=InteractionHand.MAIN_HAND;
                player.setItemInHand(hand,new ItemStack(Items.WATER_BUCKET));
                mob.interact(player,hand,Vec3.ZERO);
                if(!mob.isRemoved() || !(player.getItemInHand(hand).getItem() instanceof MobBucketItem))return 0;
                box.setItem(0,player.getItemInHand(hand));
                player.setItemInHand(hand,ItemStack.EMPTY);
                box.setChanged();
                return 1;
            }))));
    }
}
