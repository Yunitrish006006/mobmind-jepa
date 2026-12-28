package nano;

import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.Commands;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.ai.goal.TemptGoal;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.entity.animal.axolotl.Axolotl;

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
        player.sendOverlayMessage(overlay(best));
    }

    // Read only the selected mob. Never run a selector or canUse() to label it.
    private static String action(Brain b,Skills.Driver driver){
        Mob mob=b.bot;
        if(mob.isPassenger())return "乘坐中";
        if(mob.isVehicle())return "載乘中";
        if(mob.isSleeping())return "睡眠";
        if(b.goal==Goals.Goal.IDLE && "cure".equals(b.motion))return "治療中";
        if(driver==Skills.Driver.NATIVE && b.fauna!=null){
            if(Nests.pregnant(mob))return "待產";
            if(mob instanceof TamableAnimal pet && pet.isInSittingPose())return "坐下";
            if(mob instanceof Axolotl ax && ax.isPlayingDead())return "裝死";
            if(mob instanceof Animal animal && animal.isInLove())return "求偶";
            if(mob.getTarget()!=null && mob.getTarget().isAlive())return "戰鬥";
            for(var goal:((Managed)mob).jepaActions().getAvailableGoals())
                if(goal.isRunning() && goal.getGoal() instanceof TemptGoal)return "受食物吸引";
            // Vanilla owns movement now. A previously selected ecology goal
            // may still be recorded while the next decision is deferred.
            if(!mob.getNavigation().isDone())return "移動";
            if(mob.isInWater() && mob.getDeltaMovement().lengthSqr()>.001)return "游泳";
            return mob.getDeltaMovement().horizontalDistanceSqr()>.001?"移動":"閒置";
        }
        return switch(b.goal){
            case IDLE -> "閒置";
            case EAT -> "進食";
            case FLEE -> "逃跑";
            case AVOID -> "避險";
            case FORAGE -> "靠近食物";
            case SEARCH -> b.travel==null?"找食物":"遷往新棲地";
            case COMBAT -> "戰鬥";
            case PURSUE -> "追獵";
            case COURT -> "求偶";
            case REJOIN -> "跟隨親代";
            case TEND -> "照看幼體";
            case BREED -> "繁殖";
            case REST -> "休息";
            case SLEEP -> "睡眠";
            case ROOST -> "倒掛";
            case RETURN -> b.species==Species.BEE?"回巢":b.species==Species.MAGMA_CUBE?"靠近熱源":"返回";
            case SWIM -> "游泳";
            case VILLAGE -> "村落活動";
            case GROUP -> "群聚";
            case FOLLOW_PARENT -> "跟隨親代";
            case FOLLOW_OWNER -> "跟隨主人";
            case TRADE -> "交易";
            case SIT -> "坐下";
            case DEFEND -> "防衛";
            case EXPLORE -> "探索";
            case TEMPT -> "受食物吸引";
            case BEG -> "乞食";
            case BREAK_DOOR -> "破門";
            case TRAMPLE_EGG -> "踩踏龜蛋";
            case TRAVEL -> "前往目的地";
        };
    }

    private static String health(float hp){
        // Keep whole points compact and never label a living mob as dead.
        if(hp>0 && hp<.1f)return "<0.1";
        int tenths=Math.round(hp*10);
        return tenths%10==0?Integer.toString(tenths/10):tenths/10+"."+tenths%10;
    }

    static Component overlay(Brain b){
        var driver=b.caring()?Skills.Driver.ECOLOGY:b.skills.driver(b.fauna);
        var source=switch(driver){
            case JEPA -> Component.literal("[JEPA]").withStyle(ChatFormatting.AQUA);
            case ECOLOGY -> Component.literal("[生態]").withStyle(ChatFormatting.GREEN);
            case NATIVE -> Component.literal("[原版]").withStyle(ChatFormatting.LIGHT_PURPLE);
        };
        var activity=Component.literal(action(b,driver)).withStyle(ChatFormatting.YELLOW);
        if(b.goal==Goals.Goal.PURSUE && driver!=Skills.Driver.NATIVE){
            var target=b.fauna==null?b.sight.target:b.fauna.quarry();
            if(target!=null && target.isAlive() && b.species.hunts(target.getType()))
                activity.append(target.getType().getDescription());
        }
        var text=Component.empty().append(b.bot.getDisplayName()).append(b.bot.isBaby()?" 幼體 ":" ")
            .append(source).append(" ").append(activity)
            .append(Component.literal(" ｜ ").withStyle(ChatFormatting.DARK_GRAY))
            .append("飢餓 "+b.needs.hunger()/120+"%  疲勞 "+b.needs.fatigue()/120+"%")
            .append(Component.literal("  營養 "+b.nutrition.reserve()*100/Nutrition.MAX+"%").withStyle(ChatFormatting.GREEN))
            .append(Component.literal("  第 "+b.mind.life()+" 世").withStyle(ChatFormatting.GRAY))
            .append(Component.literal("  血量 "+health(b.bot.getHealth())+"/"+health(b.bot.getMaxHealth()))
                .withStyle(ChatFormatting.RED));
        if(b.digestAt>0){
            long seconds=(b.digestionLeft()+19)/20;
            text.append(Component.literal(seconds>0?"  消化中 "+seconds+" 秒":"  準備排泄").withStyle(ChatFormatting.AQUA));
        }
        return text;
    }
}
