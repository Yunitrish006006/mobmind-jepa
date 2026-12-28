package nano.mixin;

import nano.Nests;
import net.minecraft.world.entity.ai.goal.BreedGoal;
import net.minecraft.world.entity.animal.Animal;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(targets="net.minecraft.world.entity.animal.turtle.Turtle$TurtleBreedGoal")
abstract class NestTurtleBreed extends BreedGoal {
    NestTurtleBreed(Animal parent,double speed){super(parent,speed);}
    @Inject(method="breed",at=@At("TAIL"))
    private void jepaTurtleParents(CallbackInfo ci){Nests.vanilla(animal,partner);}
}
