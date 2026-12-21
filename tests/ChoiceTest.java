package nano;

import java.io.IOException;
import java.nio.file.Path;
import java.util.Random;

public final class ChoiceTest {
    private static void compare(float[] reference,float[] actual) {
        for(int i=0;i<reference.length;i++){
            assert Float.floatToRawIntBits(reference[i])==Float.floatToRawIntBits(actual[i])
                : "index "+i+" expected "+reference[i]+" got "+actual[i];
        }
    }
    public static void main(String[] args) throws IOException {
        Model model=new Model(Path.of(args[0]));
        Model.State reference=new Model.State(),choices=new Model.State();
        Random random=new Random(260406L);
        float[] observation=new float[128],action=new float[16];
        for(int sample=0;sample<256;sample++){
            for(int i=0;i<observation.length;i++)observation[i]=random.nextFloat()*2-1;
            model.encode(reference,observation);
            model.encode(choices,observation);
            model.prepareChoices(choices);
            for(int candidate=0;candidate<5;candidate++){
                for(int i=0;i<action.length;i++)action[i]=random.nextFloat()*2-1;
                model.step(reference,reference.encoded,action);
                model.stepChoice(choices,action);
                compare(reference.hidden,choices.hidden);
                compare(reference.prediction,choices.prediction);
                // Rollouts overwrite context/hidden, but must leave the prefix intact.
                model.step(reference,reference.prediction,action);
                model.step(choices,choices.prediction,action);
                compare(reference.prediction,choices.prediction);
            }
        }
        System.out.println("1,280 candidate predictions and rollouts bit-identical");
    }
}
