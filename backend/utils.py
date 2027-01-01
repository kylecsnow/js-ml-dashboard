import io
from pandas import DataFrame
from matplotlib.figure import Figure
import numpy as np
import pandas as pd
from PIL import Image
from typing import Any, List, Optional

from formulation_sampling import group_aware_sample_formulation_space


def fig2img(
    fig: Figure, dpi: str | float = "figure", bbox_inches: str | None = None
) -> Image.Image:
    """Convert a Matplotlib figure to a PIL Image and return it"""
    buf = io.BytesIO()
    fig.savefig(buf, dpi=dpi, bbox_inches=bbox_inches)
    buf.seek(0)
    img = Image.open(buf)
    return img


### D-dimensional sigmoid function with the given set of D coefficients:
def sigmoid(input_row: np.ndarray, coefs: np.ndarray) -> Any:
    value = 1 / (1 + np.exp(-1 * np.matmul(input_row, coefs)))
    return value


def wide_to_compact_format(df: DataFrame) -> DataFrame:
    """
    Convert formulation data from wide format to compact format.

    Parameters:
    df (pandas.DataFrame): Input DataFrame in wide format where:
        - Each row is a formulation
        - Each column is an ingredient with its weight percentage

    Returns:
    pandas.DataFrame: Transformed DataFrame in compact format with columns:
        - component-1_identifier, component-1_amount, component-2_identifier, component-2_amount, etc.
    """

    ### TODO: this function should ideally catch duplicate ingredient name columns if they exist and consolidate them before converting to compact format (so you don't get "Ingredient A" and "Ingredient A.1" showing up in the compact format)
    # Create an empty list to store the transformed rows
    compact_rows = []

    # Iterate through each formulation (row)
    for idx, row in df.iterrows():
        # Get non-zero ingredients and their percentages
        ingredients = row[row > 0]

        # Create a new row with alternating ingredient names and percentages
        new_row = {}
        for i, (ingredient_name, percentage) in enumerate(ingredients.items(), 1):
            new_row[f"component-{0+i}_identifier"] = ingredient_name
            new_row[f"component-{0+i}_amount"] = percentage

        compact_rows.append(new_row)

    # Convert to DataFrame
    result_df = pd.DataFrame(compact_rows)

    return result_df


def compact_to_wide_format(df: DataFrame) -> DataFrame:
    """
    Convert formulation data from compact format to wide format.

    Parameters:
    df (pandas.DataFrame): Input DataFrame in compact format where:
        - Each row is a formulation
        - Columns alternate between ingredient names and weight percentages

    Returns:
    pandas.DataFrame: Transformed DataFrame in wide format where:
        - Each row is a formulation
        - Each column is an ingredient with its weight percentage
    """
    # Create a list to store the transformed rows
    wide_rows = []

    # Get all unique ingredients across all formulations
    ingredient_columns = [col for col in df.columns if "Name" in col]
    all_ingredients = set()
    for col in ingredient_columns:
        all_ingredients.update(df[col].dropna().unique())

    # Process each formulation
    for idx, row in df.iterrows():
        # Create a dictionary with all ingredients initialized to 0
        formulation = {ingredient: 0 for ingredient in all_ingredients}

        # Fill in the actual values
        for i in range(1, len(df.columns) // 2 + 1):
            name_col = f"component-{0+i}_identifier"
            weight_col = f"component-{0+i}_amount"

            if name_col in df.columns and pd.notna(row[name_col]):
                ingredient_name = row[name_col]
                formulation[ingredient_name] = row[weight_col]

        wide_rows.append(formulation)

    # Convert to DataFrame
    result_df = pd.DataFrame(wide_rows)

    # Sort columns alphabetically for consistency
    result_df = result_df.reindex(sorted(result_df.columns), axis=1)

    return result_df


def build_synthetic_demo_dataset(
    inputs: int | dict[str, Any] = 5,
    outputs: int | dict[str, Any] = 1,
    num_rows: int = 10,
    noise: float = 0,
    coefs: np.ndarray | None = None,
    output_format: str = "compact",
    min_ingredients_per_formulation: Optional[int] = None,
    max_ingredients_per_formulation: Optional[int] = None,
    formulation_groups: Optional[List[dict[str, Any]]] = None,
) -> tuple[DataFrame, DataFrame]:

    if isinstance(inputs, int):
        num_inputs = inputs
    else:
        general_inputs = inputs["general"]
        formulation_inputs = inputs["formulation"]
        num_general_inputs = len(general_inputs)
        num_formulation_inputs = len(formulation_inputs)
        all_inputs = list(general_inputs) + list(formulation_inputs)
        num_inputs = len(all_inputs)
        if inputs["formulation"]:
            ingredient_names = list(formulation_inputs)
            formulation_constraints = [
                (formulation_inputs[input_]["min"], formulation_inputs[input_]["max"])
                for input_ in ingredient_names
            ]
            formulation_required = [
                formulation_inputs[input_].get("required", False)
                for input_ in ingredient_names
            ]

            # Build the group structure for the sampler. When no groups are
            # supplied, the sampler treats all ingredients as one implicit group.
            formulation_group_index = None
            formulation_group_constraints = None
            formulation_group_min_counts = None
            formulation_group_max_counts = None
            if formulation_groups is not None:
                name_to_idx = {name: i for i, name in enumerate(ingredient_names)}
                formulation_group_index = [0] * len(ingredient_names)
                formulation_group_constraints = []
                formulation_group_min_counts = []
                formulation_group_max_counts = []
                for g, group in enumerate(formulation_groups):
                    formulation_group_constraints.append(
                        (float(group["min"]), float(group["max"]))
                    )
                    group_size = len(group["ingredients"])
                    min_count = group.get("min_count")
                    max_count = group.get("max_count")
                    formulation_group_min_counts.append(
                        1 if min_count is None else int(min_count)
                    )
                    formulation_group_max_counts.append(
                        group_size if max_count is None else int(max_count)
                    )
                    for name in group["ingredients"]:
                        formulation_group_index[name_to_idx[name]] = g

    if isinstance(outputs, int):
        num_outputs = outputs
    else:
        num_outputs = len(outputs)

    # Randomly set coefficients for the response function, if not set by the user
    if coefs is None:
        coefs = np.array(
            [
                [np.random.uniform(-1, 1) for i in range(num_inputs)]
                for k in range(num_outputs)
            ]
        )

    # Create pandas DataFrame for the response function coefficients & name the columns
    coefs_df = pd.DataFrame(coefs)
    if isinstance(inputs, int):
        coefs_df = coefs_df.rename(
            columns={i: f"x_{i+1}" for i in range(len(coefs_df.T))}
        )
        coefs_df = coefs_df.rename(index={k: f"y_{k+1}" for k in range(len(coefs_df))})
    else:
        coefs_df = coefs_df.rename(
            columns={i: list(all_inputs)[i] for i in range(len(coefs_df.T))}
        )
        coefs_df = coefs_df.rename(
            index={k: list(outputs)[k] for k in range(len(coefs_df))}
        )

    # Generate input values
    if isinstance(inputs, int):
        num_inputs = inputs
        X = np.array(
            [
                [np.random.uniform(-2, 2) for i in range(num_inputs)]
                for j in range(num_rows)
            ]
        )
    else:
        X_general = np.array(
            [
                [np.random.uniform(-2, 2) for i in range(num_general_inputs)]
                for j in range(num_rows)
            ]
        )
        if inputs["formulation"]:
            # X_formulation = gibbs_sample_formulation_space(  # old way of doing this before Groups support was added
            X_formulation = group_aware_sample_formulation_space(
                n_ingredients=num_formulation_inputs,
                constraints=formulation_constraints,
                n_samples=num_rows,
                min_ingredients_per_formulation=min_ingredients_per_formulation,
                max_ingredients_per_formulation=max_ingredients_per_formulation,
                required=formulation_required,
                group_index=formulation_group_index,
                group_constraints=formulation_group_constraints,
                group_min_counts=formulation_group_min_counts,
                group_max_counts=formulation_group_max_counts,
            )
            X = np.concatenate((X_general, X_formulation), axis=1)
        else:
            X = X_general

    # Generate output values
    y = list()
    for k in range(num_outputs):
        y.append(list())
        for row in X:
            y[k].append(sigmoid(row, coefs[k]))

    y = np.array(y)

    if noise > 0:
        y = y + np.random.normal(0, noise, y.shape)

    # Create pandas DataFrame for the generated data & name the columns
    data_df = pd.DataFrame()

    for k in range(num_outputs):
        if isinstance(outputs, int):
            data_df[f"y_{k+1}"] = y[k]
        else:
            data_df[list(outputs)[k]] = y[k]

    for i in range(num_inputs):
        if isinstance(inputs, int):
            data_df[f"x_{i+1}"] = X[:, i]
        else:
            data_df[all_inputs[i]] = X[:, i]

    ### TODO: clean this section up
    #################################
    if isinstance(inputs, int):
        pass
    else:
        df_scaled = data_df.copy()

        for col in df_scaled.columns:
            if col in general_inputs:
                scaled_col = (df_scaled[col].to_numpy() + 2) / 4
            else:
                scaled_col = df_scaled[col]
            df_scaled[col] = scaled_col

        all_columns = dict()
        all_columns.update(general_inputs)
        all_columns.update(formulation_inputs)
        all_columns.update(outputs)

        for col in all_columns:
            if col in general_inputs or col in outputs:
                df_scaled[col] = (
                    df_scaled[col] * (all_columns[col]["max"] - all_columns[col]["min"])
                    + all_columns[col]["min"]
                )

        # concatenate column names with user's specified units, with a hyphen in between (but don't add hyphen if no units were specified)
        column_renaming = {
            col: f'{col}-{all_columns[col]["units"]}'
            for col in general_inputs
            if all_columns[col]["units"] != ""
        }
        column_renaming.update(
            {
                col: f'{col}-{all_columns[col]["units"]}'
                for col in outputs
                if all_columns[col]["units"] != ""
            }
        )
        df_scaled = df_scaled.rename(column_renaming, axis=1)
        coefs_df = coefs_df.rename(column_renaming, axis=0)
        coefs_df = coefs_df.rename(column_renaming, axis=1)

        data_df = df_scaled

        if output_format == "compact":
            formulation_column_headers = list(formulation_inputs.keys())
            formulation_df = data_df[formulation_column_headers] * 100
            formulation_df = wide_to_compact_format(formulation_df)
            data_df = data_df.drop(labels=formulation_column_headers, axis=1)
            data_df = pd.concat([data_df, formulation_df], axis=1)
        elif output_format == "wide":
            pass
        else:
            raise ValueError(
                "argument `output_format` must be either 'compact' or 'wide'."
            )
    #################################

    return data_df, coefs_df
