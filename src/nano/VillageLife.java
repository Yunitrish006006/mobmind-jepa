package nano;

import net.minecraft.core.BlockPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.ai.memory.MemoryModuleType;
import net.minecraft.world.entity.npc.villager.Villager;

// Villagers keep the vanilla inventory, sharing, trading and bed reservation.
// The food in a thrown stack belongs to neither villager until it is picked up.
public final class VillageLife {
    private VillageLife(){}
    private static final int PER_POINT=Nutrition.COST/Villager.BREEDING_FOOD_THRESHOLD;

    public static boolean harvestable(ServerLevel level,BlockPos pos){
        return !Ecology.ENABLED || Pasture.remaining(level,pos,Species.VILLAGER)==Pasture.CAPACITY;
    }

    static int food(Villager v){
        var inventory=v.getInventory();
        int points=0;
        for(int i=0;i<inventory.getContainerSize();i++){
            var stack=inventory.getItem(i);
            var food=stack.get(DataComponents.VILLAGER_FOOD);
            if(food!=null)points+=food.nutrition()*stack.getCount();
        }
        return points;
    }

    private static void credit(Villager v,int points){
        var brain=Nano.instance.brain(v);
        Needs needs=Lineages.body(v);
        int actual=Math.min(needs.hunger(),Math.clamp((long)points*PER_POINT,0,Needs.MAX));
        brain.setNeeds(new Needs(needs.hunger()-actual,needs.fatigue()));
        brain.nourish(Nano.instance,actual);
    }

    static void eat(Villager v){
        if(v.isSleeping() || v.isTrading() || v.getBrain().hasMemoryValue(MemoryModuleType.BREED_TARGET)
            || Nano.instance.brain(v).urgent() || Lineages.body(v).hunger()<5400)return;
        var inventory=v.getInventory();
        for(int i=0;i<inventory.getContainerSize();i++){
            var food=inventory.getItem(i).get(DataComponents.VILLAGER_FOOD);
            if(food!=null && food.nutrition()>0 && !inventory.removeItem(i,1).isEmpty()){
                credit(v,food.nutrition());
                return;
            }
        }
    }

    private static boolean safe(Villager v,Brain brain){
        return v.isAlive() && !v.isTrading() && !v.isPassenger() && !v.isInWater() && !v.isNoAi()
            && v.getHealth()>=v.getMaxHealth()*.75f && !brain.urgent()
            && !v.getBrain().hasMemoryValue(MemoryModuleType.NEAREST_HOSTILE)
            && Lineages.body(v).fatigue()<7200;
    }

    // Called on every vanilla start and continuation check, before either meal.
    public static boolean allowed(Villager a){
        if(!Ecology.ENABLED || Nano.instance==null)return true;
        if(!(a.getBrain().getMemory(MemoryModuleType.BREED_TARGET).orElse(null) instanceof Villager b))return false;
        var first=Nano.instance.brain(a);
        var second=Nano.instance.brain(b);
        if(first==null && second==null)return true;
        return first!=null && second!=null && Nano.test(a)==Nano.test(b) && !Nano.instance.collecting()
            && a.level()==b.level() && safe(a,first) && safe(b,second)
            && !first.mind.related(second.mind) && a.hasLineOfSight(b);
    }

    // Vanilla eats before checking the bed. Even an unsuccessful attempt
    // digests the meal, but it never creates a child or a cooldown.
    public static void digested(Villager v){
        if(Ecology.ENABLED && Nano.managed(v))credit(v,Villager.BREEDING_FOOD_THRESHOLD);
    }

    public static void inherit(Villager a,Villager b,Villager child){
        if(!Ecology.ENABLED || child==null || !Nano.managed(a) || !Nano.managed(b))return;
        var nano=Nano.instance;
        if(Nano.test(a)){
            child.addTag("jepa_nano");
            child.setSilent(true);
            child.setPersistenceRequired();
        }
        Lineages.inherit(child,nano.brain(a).mind,nano.brain(b).mind);
        nano.ecology.nativeYoung.add(child);
    }
}
