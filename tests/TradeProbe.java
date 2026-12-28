package probe;

import java.util.OptionalInt;
import java.util.UUID;
import com.mojang.authlib.GameProfile;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.MenuProvider;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.entity.FakePlayer;
import net.minecraft.commands.Commands;
import net.minecraft.network.chat.Component;
import net.minecraft.server.permissions.*;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.npc.villager.Villager;
import net.minecraft.world.inventory.MerchantMenu;
import net.minecraft.world.item.*;

// A disposable test mod. Never packaged in Nano or placed on the source server.
public class TradeProbe implements DedicatedServerModInitializer {
    // Fabric's default FakePlayer ignores menu requests. Use the actual
    // menu supplied by the villager, without opening a client connection.
    private static final class Buyer extends FakePlayer {
        Buyer(ServerLevel level){
            super(level,new GameProfile(UUID.randomUUID(),"TradeProbe"));
        }
        @Override public OptionalInt openMenu(MenuProvider provider){
            var menu=provider.createMenu(1,getInventory(),this);
            if(menu==null)return OptionalInt.empty();
            containerMenu=menu;
            return OptionalInt.of(menu.containerId);
        }
    }
    public void onInitializeServer(){
        CommandRegistrationCallback.EVENT.register((dispatcher,ctx,env)->dispatcher.register(
            Commands.literal("probe_trade").requires(Commands.hasPermission(
                    new PermissionCheck.Require(Permissions.COMMANDS_ADMIN)))
            .executes(c->{
                var source=c.getSource();
                if(!(source.getEntity() instanceof Villager seller))return 0;
                var buyer=new Buyer(source.getLevel());
                buyer.snapTo(seller.getX(),seller.getY(),seller.getZ()+1,180,0);
                seller.interact(buyer,InteractionHand.MAIN_HAND,net.minecraft.world.phys.Vec3.ZERO);
                if(!(buyer.containerMenu instanceof MerchantMenu menu))return 0;
                try{
                    if(!seller.isTrading() || !menu.stillValid(buyer))return 0;
                    menu.getSlot(0).setByPlayer(new ItemStack(Items.WHEAT,17));
                    menu.updateSellItem();
                    var output=menu.getSlot(2).safeTake(1,1,buyer);
                    if(!output.is(Items.EMERALD) || output.getCount()!=1 || menu.getSlot(0).hasItem()
                        || !menu.getOffers().getFirst().isOutOfStock())return 0;
                    source.sendSuccess(()->Component.literal("[JEPA] traded=17wheat output=1emerald"),false);
                    return 1;
                }finally{
                    menu.removed(buyer);
                }
            })));
    }
}
