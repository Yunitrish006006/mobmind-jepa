package nano;

import net.minecraft.world.entity.Entity;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.ai.goal.GoalSelector;

public interface Managed {
    void jepaMarkNew();
    boolean jepaTakeNew();
    void jepaStopGoals();
    GoalSelector jepaActions();
    GoalSelector jepaTargets();
    void jepaCustomStep(ServerLevel level);
    static void mark(Entity entity){
        if(entity instanceof Managed m)m.jepaMarkNew();
    }
}
