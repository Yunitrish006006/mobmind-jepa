package nano;

import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import java.util.IdentityHashMap;
import java.util.Locale;
import java.util.UUID;
import java.util.function.Predicate;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import static net.minecraft.commands.Commands.literal;
import net.minecraft.network.chat.ClickEvent;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.PermissionCheck;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.projectile.ProjectileUtil;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.AABB;

// Only the opt-in tag survives reconnect. Never keep a target or a chunk loaded.
final class Hud {
    private static final String TAG="mm_hud";
    private static final HudOptions OPTIONS=HudOptions.read();
    private static final Predicate<CommandSourceStack> ADMIN=Commands.hasPermission(
        new PermissionCheck.Require(Permissions.COMMANDS_ADMIN));
    private static final IdentityHashMap<ServerPlayer,Hud> sessions=new IdentityHashMap<>();
    private final HudCursor cursor=new HudCursor();
    private UUID lock;
    private int entityId;
    private boolean writing;

    static void init(){
        if(OPTIONS.access()==HudOptions.Access.OFF)return;
        ServerLifecycleEvents.SERVER_STOPPED.register(server->sessions.clear());
        ServerTickEvents.END_SERVER_TICK.register(server->{
            int tick=server.getTickCount();
            for(var p:server.getPlayerList().getPlayers()){
                if((tick+p.getId())%4!=0)continue;
                if(!p.entityTags().contains(TAG) || !p.isAlive() || p.getCamera()!=p){
                    clear(p);
                    continue;
                }
                boolean admin=ADMIN.test(p.createCommandSourceStack());
                if(!OPTIONS.allows(admin)){clear(p);continue;}
                sessions.computeIfAbsent(p,key->new Hud()).update(p,admin,(tick+p.getId())%8==0);
            }
        });
    }

    static Mob aim(ServerPlayer p){
        if(!p.isAlive() || p.getCamera()!=p)return null;
        var eye=p.getEyePosition();
        var end=p.level().clip(new ClipContext(eye,eye.add(p.getLookAngle().scale(18)),
            ClipContext.Block.COLLIDER,ClipContext.Fluid.NONE,p)).getLocation();
        // Test eligibility after the closest hit so an unmanaged mob also occludes.
        var hit=ProjectileUtil.getEntityHitResult(p,eye,end,new AABB(eye,end).inflate(1),
            e->e.isPickable() && !e.isSpectator() && !e.isInvisibleTo(p),eye.distanceToSqr(end));
        return hit!=null && hit.getEntity() instanceof Mob mob && mob.isAlive() && Nano.managed(mob)?mob:null;
    }

    static boolean locked(ServerPlayer p){
        var h=sessions.get(p);
        return h!=null && h.lock!=null;
    }

    static Mob target(ServerPlayer p){
        var h=sessions.get(p);
        if(h==null || h.lock==null)return aim(p);
        if(!p.isAlive() || p.getCamera()!=p || !(p.level().getEntity(h.entityId) instanceof Mob mob)
            || !h.lock.equals(mob.getUUID()) || !mob.isAlive() || mob.isInvisibleTo(p)
            || !Nano.managed(mob) || p.distanceToSqr(mob)>32*32){
            h.lock=null;
            return null;
        }
        return p.hasLineOfSight(mob)?mob:null;
    }

    private void erase(ServerPlayer p){
        cursor.hide(p);
        if(writing)p.sendOverlayMessage(Component.empty());
        writing=false;
    }

    static void clear(ServerPlayer p){
        var h=sessions.remove(p);
        if(h!=null)h.erase(p);
    }

    private void update(ServerPlayer p,boolean admin,boolean refresh){
        boolean wasLocked=lock!=null;
        Mob mob=target(p);
        if(mob==null){
            if(lock==null){
                erase(p);
                if(wasLocked)p.sendSystemMessage(Component.literal("目標已離開觀察範圍，已解除鎖定。"));
            }else{
                if(cursor.id()!=-1 || !writing || refresh)
                    p.sendOverlayMessage(Component.literal("鎖定中 · 視線受阻").withStyle(ChatFormatting.GOLD));
                cursor.hide(p);
                writing=true;
            }
            return;
        }
        if(cursor.id()==-1 || entityId!=mob.getId() || refresh){
            var text=HudText.overlay(Nano.instance.brain(mob),admin?HudOptions.FULL:OPTIONS.fields());
            p.sendOverlayMessage(lock==null?text:Component.empty()
                .append(Component.literal("[鎖定] ").withStyle(ChatFormatting.GOLD)).append(text));
            writing=true;
        }
        cursor.show(p,mob,lock!=null);
        entityId=mob.getId();
    }

    static void commands(LiteralArgumentBuilder<CommandSourceStack> root){
        if(OPTIONS.access()==HudOptions.Access.OFF)return;
        root.then(playerCommand("hud").executes(c->menu(c.getSource()))
            .then(literal("on").executes(c->toggle(c.getSource(),true)))
            .then(literal("off").executes(c->toggle(c.getSource(),false)))
            .then(literal("details").requires(ADMIN).executes(c->details(c.getSource()))));
        root.then(playerCommand("lock").executes(c->lock(c.getSource())));
        root.then(playerCommand("unlock").executes(c->{
            var s=c.getSource();
            clear(s.getPlayerOrException());
            s.sendSuccess(()->Component.literal("已解除鎖定。"),false);
            return 1;
        }));
    }

    private static LiteralArgumentBuilder<CommandSourceStack> playerCommand(String name){
        var node=literal(name);
        return OPTIONS.access()==HudOptions.Access.ADMIN?node.requires(ADMIN):node;
    }
    private static Component button(String label,String command,ChatFormatting color){
        return Component.literal(" ["+label+"]").withStyle(style->style.withColor(color)
            .withClickEvent(new ClickEvent.RunCommand("/jepa "+command)));
    }
    private static int menu(CommandSourceStack s) throws CommandSyntaxException{
        var p=s.getPlayerOrException();
        var menu=Component.literal("生物資訊欄 "+(!p.entityTags().contains(TAG)?"已關閉":locked(p)?"已鎖定":"跟隨準星"))
            .append(button("開","hud on",ChatFormatting.GREEN)).append(button("關","hud off",ChatFormatting.GRAY))
            .append(button("鎖定","lock",ChatFormatting.GOLD)).append(button("解鎖","unlock",ChatFormatting.AQUA));
        if(ADMIN.test(s))menu.append(button("詳細","hud details",ChatFormatting.YELLOW));
        s.sendSuccess(()->menu,false);
        return 1;
    }
    private static int toggle(CommandSourceStack s,boolean enabled) throws CommandSyntaxException{
        var p=s.getPlayerOrException();
        if(enabled){
            if(!enable(p,s))return 0;
        }else{
            p.removeTag(TAG);
            clear(p);
        }
        s.sendSuccess(()->Component.literal(enabled?"已開啟資訊欄，請將準星對準生物。":"已關閉資訊欄並解除鎖定。"),false);
        return 1;
    }
    private static boolean enable(ServerPlayer p,CommandSourceStack s){
        if(p.entityTags().contains(TAG) || p.addTag(TAG))return true;
        s.sendFailure(Component.literal("玩家標籤已滿，無法開啟資訊欄。"));
        return false;
    }
    private static int lock(CommandSourceStack s) throws CommandSyntaxException{
        var p=s.getPlayerOrException();
        Mob mob=aim(p);
        if(mob==null || p.distanceToSqr(mob)>32*32){
            s.sendFailure(Component.literal("請將準星對準 18 格內可觀察的生物。"));
            return 0;
        }
        if(!enable(p,s))return 0;
        var h=sessions.computeIfAbsent(p,key->new Hud());
        h.lock=mob.getUUID();
        h.entityId=mob.getId();
        h.update(p,ADMIN.test(p.createCommandSourceStack()),true);
        s.sendSuccess(()->Component.literal("已鎖定 ").append(mob.getName()).append("，使用 /jepa unlock 解除。"),false);
        return 1;
    }
    private static int details(CommandSourceStack s) throws CommandSyntaxException{
        var p=s.getPlayerOrException();
        var mob=target(p);
        if(mob==null){
            s.sendFailure(Component.literal("目前沒有可見的觀察目標。"));
            return 0;
        }
        var b=Nano.instance.brain(mob);
        var g=b.goals;
        var mind=b.mind;
        int now=mob.tickCount;
        var text=Component.empty().append(HudText.overlay(b,HudOptions.FULL))
            .append("\n決策 "+b.goal+" · 評分 "+g.best+" "+g.score+" / "+g.runner+" "+g.second
                +" · 決策次數 "+b.decisions+" · 切換 "+b.changed)
            .append("\n近期記憶 · 威脅 "+(b.memory.recent(Memory.DANGER,now)>=0?"有":"無")
                +" · 受傷 "+(b.memory.recent(Memory.PAIN,now)>=0?"有":"無")
                +" · 食物 "+(b.memory.recent(Memory.FOOD,now)>=0?"有":"無"))
            .append("\n地點記憶 "+(b.history==null?"關閉":b.history.mode+" "+b.history.info()));
        if(b.history!=null){
            long time=s.getServer().overworld().getGameTime();
            for(var site:Lineages.places(mob).sites())
                text.append(String.format(Locale.ROOT,"\n  %s %s (%d, %d, %d) 權重 %.2f",site.kind(),
                    site.dimension(),site.x(),site.y(),site.z(),site.weight(time,b.history.mode)));
        }
        text.append("\n血系 "+mind.lineage()+" · 第 "+mind.life()+" 世");
        var parents=mind.parents();
        if(parents!=null){
            text.append("\n親代 "+ancestors(parents.a(),parents.b()))
                .append("\n祖代 "+ancestors(parents.aa(),parents.ab(),parents.ba(),parents.bb()));
        }
        s.sendSuccess(()->text,false);
        return 1;
    }
    private static String ancestors(String... ids){
        return String.join(" / ",java.util.Arrays.stream(ids).map(id->id==null?"未知":id).toList());
    }
}
