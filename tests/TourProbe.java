package nano;

import net.minecraft.commands.arguments.IntegerArgument;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.entity.FakePlayer;
import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.Mob;
import net.minecraft.server.permissions.PermissionSet;
import static net.minecraft.commands.Commands.*;

// Disposable server only. FakePlayer is not in @a. Dispatch the same functions
// as the datapack tick, keeping the visitor's trigger commands unprivileged.
public final class TourProbe implements DedicatedServerModInitializer {
    public void onInitializeServer(){
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->d.register(
            literal("tourprobe").then(argument("action",IntegerArgument.integer(0,100))
                .executes(c->{
                    var src=c.getSource();
                    var player=FakePlayer.get(src.getLevel());
                    var visitor=player.createCommandSourceStack().withPermission(PermissionSet.NO_PERMISSIONS);
                    var server=src.withEntity(player).withPosition(player.position());
                    int action=IntegerArgument.getInteger(c,"action");
                    var commands=src.getServer().getCommands();
                    switch(action){
                        case 0 -> {
                            var board=src.getServer().getScoreboard();
                            int value=board.getOrCreatePlayerScore(player,board.getObjective("safari")).get();
                            src.sendSuccess(()->Component.literal("[JEPA] trigger="+value+" x="+player.getBlockX()
                                +" z="+player.getBlockZ()+" y="+player.getBlockY()+" creative="+player.isCreative()
                                +" hud="+player.entityTags().contains("mm_hud")+" waiting="+player.entityTags().contains("mm_wait")),false);
                        }
                        case 1 -> commands.performPrefixedCommand(visitor,"safari");
                        case 2 -> commands.performPrefixedCommand(server,"scoreboard players enable @s safari");
                        case 3 -> commands.performPrefixedCommand(server,"function safari:select");
                        case 4 -> commands.performPrefixedCommand(server,"function safari:arrive");
                        case 5 -> commands.performPrefixedCommand(server,"function safari:join");
                        case 6 -> src.getLevel().tickPrecipitation(net.minecraft.core.BlockPos.containing(src.getPosition()));
                        case 7 -> {
                            if(!(src.getEntity() instanceof Mob mob) || !Nano.managed(mob))return 0;
                            var line=HudText.overlay(Nano.instance.brain(mob),HudOptions.FULL).getString();
                            src.sendSuccess(()->Component.literal("[JEPA] hud="+line),false);
                        }
                        default -> commands.performPrefixedCommand(visitor,"trigger safari set "+action);
                    }
                    return 1;
                }))));
    }
}
