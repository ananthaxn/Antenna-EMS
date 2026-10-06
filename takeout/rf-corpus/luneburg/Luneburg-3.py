import modules.stl_generator_pymesh as stl_gen
import numpy as np

if __name__ == "__main__":

    # --- MODIFICATION FOR 20-25 GHz ---
    # We scaled k down from 100 to 45.
    # Wavelength at 25 GHz is 12mm. The lattice structure must be finer than lambda/2 (6mm).
    # With k=45, the lattice step is 5.625mm, which works for this frequency.
    # Final Diameter = 90mm.
    
    k = 45.0             ## Scale factor (in mm)
    radius = 1.0         ## Unscaled sphere radius (Do not change this)
    square_hole_size = 0.2 ## Unscaled hole size (Do not change this, it maintains the ratio)
    
    diameter = radius * 2
    resolution = 4       ## Sphere resolution (Increase to 5 or 6 for smoother print surface if desired)
    step = diameter / 16 ## Square holes resolution (relative to unit sphere)

    print(f"Generating Luneburg Lens for 20-25 GHz...")
    print(f"Dimensions: {diameter*k}mm Diameter")
    
    print("Started process...")
    # Generate the sphere mesh
    sphere = stl_gen.generate_sphere(radius=radius, resolution=resolution)

    print("Sphere generated. Adding holes...")

    for y in np.arange(-diameter, diameter, step):
        for x in np.arange(-diameter, diameter, step):
            # The variability function defines the refractive index profile
            hole_variability = (((abs(x*x)+abs(y*y))) + square_hole_size*3)/3
            A = square_hole_size * hole_variability
            sphere = stl_gen.add_square_hole_to_mesh(L=diameter, A=A, xy_position=[x,y], mesh=sphere)

    print("Luneburg lens generated, scaling up...")
    # Scale up the mesh
    scaled_sphere = stl_gen.scale_model(mesh=sphere, scale_factor=k)

    print("Exporting model to .stl")
    # Saved with a new name to avoid overwriting your old results
    stl_gen.export_to_stl(mesh=scaled_sphere, filename="luneburg_20-25ghz.stl")
    
    print("Done! Check your folder for luneburg_20-25ghz.stl")