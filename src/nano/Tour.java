package nano;

import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.commands.Commands;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Mob;

// Only the private play launcher enables the companion datapack and this overlay.
// The alias forwards a vanilla trigger with the player's original permissions.
final class Tour {
    static final boolean ENABLED=Ecology.ENABLED && Boolean.getBoolean("jepa.tour");
    static void request(Brain b){
        if(b.bot.entityTags().contains("mm_guest") && b.bot.removeTag("mm_meal"))
            b.overrideNeeds(Needs.percent(b.species==Species.VILLAGER?20:90,0));
    }
    static void init(){
        if(!ENABLED)return;
        CommandRegistrationCallback.EVENT.register((dispatcher,context,env)->dispatcher.register(
            Commands.literal("safari").executes(c->{
                var source=c.getSource();
                source.getPlayerOrException();
                source.getServer().getCommands().performPrefixedCommand(source,"trigger safari set 1");
                return 1;
            })));
        ServerTickEvents.END_SERVER_TICK.register(server->{
            if(server.getTickCount()%10!=0)return;
            for(var player:server.getPlayerList().getPlayers())
                if(player.entityTags().contains("mm_hud"))observe(player);
        });
    }
    private static void observe(ServerPlayer player){
        var look=player.getLookAngle();
        var eye=player.getEyePosition();
        Brain best=null;
        double score=.8;
        for(var mob:player.level().getEntitiesOfClass(Mob.class,player.getBoundingBox().inflate(18),Nano::managed)){
            var delta=mob.getEyePosition().subtract(eye);
            double weight=look.dot(delta.normalize())-.003*delta.length();
            if(weight>score && mob.isAlive()){
                score=weight;
                best=Nano.instance.brain(mob);
            }
        }
        if(best==null){
            player.sendOverlayMessage(Component.literal("§b/safari §f開啟生態導覽  §7·  看向生物查看需求"));
            return;
        }
        String action=switch(best.goal){
            case EAT -> "進食";
            case FLEE, AVOID -> "避險";
            case FORAGE, SEARCH -> "找食物";
            case COMBAT, PURSUE -> "追擊";
            case COURT, BREED -> "求偶";
            case REST, SLEEP, ROOST -> "休息";
            case RETURN -> best.species==Species.BEE?"回巢":"返回";
            case SWIM -> "游泳";
            case VILLAGE -> "村落活動";
            case GROUP, FOLLOW_PARENT, FOLLOW_OWNER -> "跟隨";
            case TRADE -> "交易";
            case SIT -> "坐下";
            case DEFEND -> "防衛";
            case EXPLORE -> "探索";
            default -> Nests.pregnant(best.bot)?"待產":"原版活動";
        };
        var text=Component.empty().append(best.bot.getDisplayName()).append(best.bot.isBaby()?" §b幼體":"")
            .append("  §e"+action+"  §f飢餓 "+best.needs.hunger()/120+"%  疲勞 "+best.needs.fatigue()/120
                +"%  §a營養 "+best.nutrition.reserve()+"  §7生命 "+best.mind.life());
        if(best.digestAt>0){
            long seconds=(best.digestionLeft()+19)/20;
            text.append(seconds>0?"  §b消化中 "+seconds+" 秒":"  §b準備排泄");
        }
        player.sendOverlayMessage(text);
    }
}
